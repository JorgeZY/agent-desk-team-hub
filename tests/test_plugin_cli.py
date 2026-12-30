"""Install the marketplace into an empty profile and run genuine slash commands and Skill."""

import json
import os
import subprocess
import uuid
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from test_agents import CARD, register
from test_claude_cli import CLI, fake_model  # noqa: F401
from test_native_plugin import from_terminal
from test_town import PORTRAITS, display

pytestmark = pytest.mark.skipif(
    not CLI, reason="set TEAM_HUB_CLAUDE_BIN to the Claude Code executable"
)


def test_marketplace_session(tmp_path, lab, people, fake_model, robot_pixels):  # noqa: F811
    assert Path(CLI).is_absolute()
    _, user, recipient = people
    tmp = tmp_path
    project = tmp / "project space"
    project.mkdir()
    settings = tmp / "empty settings"
    settings.mkdir()
    home = tmp / "isolated client"
    market = tmp / "private marketplace"
    data = user.get("plugin/marketplace.zip").raise_for_status().content
    with ZipFile(BytesIO(data)) as package:
        package.extractall(market)
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in [
            "SYSTEMDRIVE",
            "PROGRAMDATA",
            "PROGRAMFILES",
            "PROGRAMFILES(X86)",
            "SYSTEMROOT",
            "PATH",
            "OS",
            "WINDIR",
            "PATHEXT",
            "COMSPEC",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
            "TEMP",
            "TMP",
            "HOME",
            "LANG",
        ]
    }
    env.update(
        CLAUDE_CONFIG_DIR=str(settings),
        TEAM_HUB_HOME=str(home),
        ANTHROPIC_BASE_URL=f"http://127.0.0.1:{fake_model.server_port}",
        ANTHROPIC_API_KEY="sk-ant-test-local-only",
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
        DISABLE_AUTOUPDATER="1",
        ENABLE_TOOL_SEARCH="false",
        NO_PROXY="127.0.0.1,localhost",
        PYTHONUTF8="1",
    )

    def cli(*args):
        result = subprocess.run(
            [CLI, *args],
            env=env,
            cwd=project,
            stdin=subprocess.DEVNULL,
            capture_output=True,
            timeout=70,
        )
        assert result.returncode == 0, (result.stderr + result.stdout)[:350]
        return result.stdout.decode("utf8", errors="replace")

    cli("plugin", "validate", str(market))
    cli("plugin", "validate", str(market / "plugins/hub"))
    cli("plugin", "marketplace", "add", str(market))
    cli("plugin", "install", "hub@agent-team-hub", "--scope", "user")
    assert "hub@agent-team-hub" in cli("plugin", "list")
    fake_model.plugin = True

    def invoke(prompt, sid, resume=False, action=None):
        fake_model.use_id = "toolu_" + uuid.uuid4().hex
        fake_model.result = None
        fake_model.desk_result = None
        fake_model.tool = "Skill" if action else ""
        fake_model.params = {"skill": "hub:run", "args": json.dumps(action)} if action else {}
        events = cli(
            "-p",
            prompt,
            "--output-format",
            "stream-json",
            "--verbose",
            "--include-hook-events",
            "--resume" if resume else "--session-id",
            sid,
            "--setting-sources",
            "user",
            "--tools",
            "Skill",
            "--allowedTools",
            "Skill",
            "--max-turns",
            "3",
        )
        out = fake_model.desk_result
        assert out and not any(
            word in str(out) for word in [sid, project.name, "plug_", "screen_"]
        ), str(out)[:170]
        if not out.get("local_preview") and not out.get("pairing"):
            return out
        # A headless integration test may inspect the human UI via hook events.
        # The loopback model sees only the redacted additionalContext.
        for line in events.splitlines():
            event = json.loads(line)
            if event.get("subtype") != "hook_response":
                continue
            raw = event.get("stdout", "").strip()
            if raw.startswith("{") and "systemMessage" in raw:
                message = json.loads(raw).get("systemMessage", "")
                if "配对码" in message or "仅本机预览" in message:
                    return from_terminal(out, message)
        raise AssertionError("Missing human-only hook output")

    sid = str(uuid.uuid4())
    p = invoke("/hub:connect " + lab.url, sid)
    assert "HTTP 明文" in p["warning"] and "HTTPS" in p["warning"]
    assert user.post(
        "pair/approve", json={"code": p["pairing_code"], "with_desk": True, "with_topics": True}
    ).is_success
    paired = invoke("/hub:connect", sid, True)
    assert paired["paired"] and paired["warning"] == p["warning"]
    assert not invoke("/hub:watch off", sid, True)["enabled"]
    assert not invoke("/hub:watch status", sid, True)["enabled"]
    assert invoke("/hub:watch on", sid, True)["enabled"]
    assert not invoke("/hub:inbox 进度", sid, True)["items"]
    enabled = invoke("/hub:control on", sid, True)
    assert enabled["enabled"] and enabled["web"] and enabled["device"]
    assert not invoke("/hub:control status", str(uuid.uuid4()))["enabled"]
    assert not invoke("/hub:control off", sid, True)["enabled"]
    draft = invoke("/hub:agent 创建测试角色", sid, True, {"op": "create", **CARD})
    assert draft["local_preview"] and not user.get("agents").json()["agents"]
    assert "error" in invoke(draft["confirm"], str(uuid.uuid4()))
    created = invoke(draft["confirm"], sid, True)
    assert created["role"]["here"] and created["committed"] == "create"
    design = {"hair": "waves", "color": "violet", "glasses": "round", "item": "star"}
    hd = invoke("/hub:avatar 紫发天文学家，戴圆眼镜", sid, True, {"op": "avatar", "design": design})
    assert hd["local_preview"] and hd["description"]["size"] == 64
    assert all(hd["description"]["design"][k] == v for k, v in design.items())
    assert user.get("me").json()["avatar"] == user.me["avatar"]
    assert invoke(hd["confirm"], sid, True)["committed"] == "avatar"
    assert user.get("me").json()["avatar"].startswith("look1-")
    pixels = robot_pixels
    drawing = invoke("/hub:avatar 一个像素机器人", sid, True, {"op": "avatar", "pixels": pixels})
    assert drawing["local_preview"] and drawing["description"]["pixels"] == pixels
    assert user.get("me").json()["avatar"] != "".join(pixels)
    assert invoke(drawing["confirm"], sid, True)["committed"] == "avatar"
    assert user.get("me").json()["avatar"] == "".join(pixels)
    assert user.get("agents").json()["agents"][0]["avatar"] == CARD["avatar"]
    # Deliver the portrait just drawn, then use an Agent from this same real
    # Claude session. A separate read-only screen must keep both routes intact.
    screen, recipient_session, _ = display(lab, recipient)
    target = register(recipient_session, name="演示顾问", avatar="chick")
    courier = created["role"]
    request = dict(
        op="delegate",
        agent_id=target["agent_id"],
        agent_version=target["version"],
        topic="周四可以演示吗？",
        question="private context",
    )
    for use_role in (False, True):
        command = "/hub:delegate 问演示顾问，周四可以演示吗？"
        if use_role:
            command += " 让我的订单小獭送信。"
            request.update(from_agent_id=courier["agent_id"], from_agent_version=courier["version"])
        plan = invoke(command, sid, True, request)
        expected = "我的 Agent · " + CARD["name"] if use_role else "我的个人形象"
        assert plan["description"]["visitor"] == expected
        assert invoke(plan["confirm"], sid, True)["committed"] == "delegate"
        frame = screen.get("desk", headers=PORTRAITS).raise_for_status().json()["team"]
        row = frame["feed"]["in"][0]
        assert row["avatar"] == target["avatar"]
        assert row["peer_avatar"] == (CARD["avatar"] if use_role else "".join(pixels))
        assert row.get("peer_agent") == (CARD["name"] if use_role else None)
        assert "private context" not in str(frame)
    assert not invoke("/hub:agent", str(uuid.uuid4()))["roles"][0]["here"]
    assert invoke("/hub:agent", sid, True)["roles"][0]["here"]
    assert invoke("/hub:disconnect", sid, True)["revoked"]
