"""Install the marketplace into an empty profile and run genuine slash commands and Skill."""

import json
import os
import subprocess
import uuid
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

import pytest
from test_agents import CARD
from test_claude_cli import CLI, fake_model  # noqa: F401

pytestmark = pytest.mark.skipif(
    not CLI, reason="set TEAM_HUB_CLAUDE_BIN to the Claude Code executable"
)


def test_marketplace_session(tmp_path, lab, people, fake_model):  # noqa: F811
    assert Path(CLI).is_absolute()
    _, user, _ = people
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
    cli("plugin", "validate", str(market / "plugins/desk"))
    cli("plugin", "marketplace", "add", str(market))
    cli("plugin", "install", "desk@agent-desk", "--scope", "user")
    assert "desk@agent-desk" in cli("plugin", "list")
    fake_model.plugin = True

    def invoke(prompt, sid, resume=False, action=None):
        fake_model.use_id = "toolu_" + uuid.uuid4().hex
        fake_model.result = None
        fake_model.desk_result = None
        fake_model.tool = "Skill" if action else ""
        fake_model.params = {"skill": "desk:run", "args": json.dumps(action)} if action else {}
        cli(
            "-p",
            prompt,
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
        return out

    sid = str(uuid.uuid4())
    p = invoke("/desk:connect " + lab.url, sid)
    assert user.post("pair/approve", json={"code": p["pairing_code"]}).is_success
    assert invoke("/desk:connect", sid, True)["paired"]
    draft = invoke("Create a test role", sid, True, {"op": "create", **CARD})
    assert draft["local_preview"] and not user.get("agents").json()["agents"]
    assert "error" in invoke(draft["confirm"], str(uuid.uuid4()))
    created = invoke(draft["confirm"], sid, True)
    assert created["role"]["here"] and created["committed"] == "create"
    pixels = ["0" * 16] + ["01" + "7" * 12 + "10"] * 14 + ["0" * 16]
    drawing = invoke("/desk:avatar 一只像素方块", sid, True, {"op": "avatar", "pixels": pixels})
    assert drawing["local_preview"] and drawing["description"]["pixels"] == pixels
    assert user.get("me").json()["avatar"] != "".join(pixels)
    assert invoke(drawing["confirm"], sid, True)["committed"] == "avatar"
    assert user.get("me").json()["avatar"] == "".join(pixels)
    assert user.get("agents").json()["agents"][0]["avatar"] == CARD["avatar"]
    assert not invoke("/desk:agent", str(uuid.uuid4()))["roles"][0]["here"]
    assert invoke("/desk:agent", sid, True)["roles"][0]["here"]
    assert invoke("/desk:disconnect", sid, True)["revoked"]
