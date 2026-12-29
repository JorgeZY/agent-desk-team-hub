"""Run the distributable JS hook as two users, with no MCP or model process."""

import json
import os
import re
import shutil
import subprocess
import uuid
from pathlib import Path

import pytest
from test_agents import CARD

from client import routing

ROOT = Path(__file__).resolve().parents[1]
HOOK = ROOT / "plugins" / "desk" / "bin" / "entry.mjs"
NODE = shutil.which("node")
pytestmark = pytest.mark.skipif(not NODE, reason="Node.js 20+ required for native plugin tests")


class Desk:
    def __init__(self, tmp, name):
        self.home = tmp / (name + " home")
        self.root = tmp / (name + " project")
        self.root.mkdir()
        self.sid = str(uuid.uuid4())

    def hook(self, values, **override):
        event = {"cwd": str(self.root), "session_id": self.sid, **values, **override}
        result = subprocess.run(
            [NODE, str(HOOK)],
            env={
                **os.environ,
                "CLAUDE_PROJECT_DIR": str(self.root),
                "TEAM_HUB_HOME": str(self.home),
            },
            input=json.dumps(event).encode(),
            cwd=self.root,
            capture_output=True,
            timeout=10,
            check=True,
        )
        assert not result.stderr
        if not result.stdout:
            return None
        raw = result.stdout.decode("utf8")
        assert not re.search(r"(?:plug|screen)_[\w-]{43}", raw)
        assert all(k not in raw for k in ("/routing/", self.sid, str(self.root)))
        data = json.loads(raw)["hookSpecificOutput"]
        assert data["hookEventName"] == event["hook_event_name"]
        text = data["additionalContext"]
        if text.startswith("DESK_RESULT "):
            return json.loads(text.split(" ", 1)[1])
        return text

    def command(self, name, args="", **override):
        return self.hook(
            {
                "hook_event_name": "UserPromptExpansion",
                "expansion_type": "slash_command",
                "command_name": "desk:" + name,
                "command_source": "plugin",
                "command_args": args,
            },
            **override,
        )

    def run(self, op, **fields):
        return self.hook(
            {
                "hook_event_name": "PostToolUse",
                "tool_name": "Skill",
                "tool_input": {"skill": "desk:run", "args": json.dumps({"op": op, **fields})},
                "tool_use_id": "toolu_demo",
                "tool_response": {"success": True, "commandName": "desk:run"},
            }
        )

    def pair(self, lab, human, display=False):
        start = self.command("connect", lab.url)
        assert "claim" not in start
        response = human.post(
            "pair/approve", json={"code": start["pairing_code"], "with_desk": display}
        )
        assert response.is_success, response.text
        done = self.command("connect")
        assert done["paired"] and done["desk_enabled"] == display
        assert (self.home / "desk-link.json").is_file() == display
        return json.loads((self.home / "plugin/connection.json").read_bytes())

    def confirm(self, preview):
        assert preview.get("local_preview"), preview
        return self.command("confirm", preview["confirm"].split()[1])


def test_plugin_local_first(tmp_path, lab, people, monkeypatch):
    admin, a, b = people
    sales = Desk(tmp_path, "sales")
    product = Desk(tmp_path, "product")
    assert "error" in sales.command("connect", "http://10.0.0.1")
    assert "error" in sales.command("connect", lab.url + "/login")
    sales.pair(lab, a)
    cfg = product.pair(lab, b, True)
    notes = "LOCAL-ONLY-CHECKLIST"
    other = str(uuid.uuid4())
    private = product.run("create", **CARD, instructions=notes)
    code = private["confirm"].split()[1]
    assert "error" in product.command("confirm", code, session_id=other)
    assert product.command("confirm", code, agent_id="subagent") is None
    assert product.command("confirm", code, command_source="projectSettings") is None
    assert "error" in product.run("confirm", code=code)
    assert b.get("agents").json()["agents"] == []
    role = product.confirm(private)["role"]
    assert role["here"] and "error" in product.confirm(private)
    assert notes not in b.get("agents").text
    assert (product.home / "routing/agents" / (role["agent_id"] + ".json")).is_file()
    monkeypatch.setenv("TEAM_HUB_HOME", str(product.home))
    v1 = routing.local_session(product.sid, str(product.root))
    python = lab.client(cfg["token"])
    python.headers["X-Desk-Session"] = routing.proof(v1["tag"], lab.url)
    assert python.get("agents").json()["agents"][0]["here"]
    assert not product.command("agent", session_id=other)["roles"][0]["here"]
    other_dir = tmp_path / "unrelated"
    other_dir.mkdir()
    orig = product.root
    product.root = other_dir
    assert not product.command("agent")["roles"][0]["here"]
    product.root = orig
    second = product.confirm(product.run("create", **{**CARD, "name": "演示小熊"}))
    assert second["role"]["here"] and len(product.run("mine")["roles"]) == 2
    result = sales.command("find", "小獭")
    target = result["agents"][0]
    assert sales.command("find", role["agent_id"])["agents"] == [target]
    assert target in sales.command("find", "谁能看订单分页")["agents"]
    params = dict(
        agent_id=target["agent_id"],
        agent_version=target["version"],
        topic="确认公开范围",
        question="CONFIRMED-QUESTION",
    )
    unsafe = sales.run("delegate", **{**params, "question": sales.sid})
    assert "error" in unsafe
    preview = sales.run("delegate", **params)
    assert "我的个人形象" in str(preview)
    assert a.get("letters").json()["total"] == 0 and b.get("letters").json()["total"] == 0
    sent = sales.confirm(preview)["letter"]
    assert sent["state"] == "open"
    key = sent["id"]
    assert admin.get("letters/" + key).status_code == 404
    assert product.command("inbox", session_id=other)["items"] == []
    pending = product.command("inbox")
    assert pending["items"][0]["id"] == key
    assert "CONFIRMED-QUESTION" not in str(pending)
    envelope = product.command("inbox", "信封 " + key)
    assert envelope["id"] == key and "accept" in envelope["allowed"]
    assert "topic" not in envelope and "question" not in envelope
    assert sales.command("inbox", "进度 " + key)["state"] == "open"
    assert "error" in product.command("inbox", key)
    accept = product.run("accept", letter_id=key, version=sent["version"])
    assert product.confirm(accept)["state"] == "accepted"
    task = product.run("read", letter_id=key)
    assert task["local_instructions"] == notes and task["letter"]["question"] == params["question"]
    assert sales.run("status", letter_id=key)["picked_at"]
    answer = product.run(
        "reply",
        letter_id=key,
        version=task["letter"]["version"],
        answer="REVIEWED-RESULT",
        source="公开清单",
    )
    assert sales.run("read", letter_id=key)["letter"]["answer"] is None
    assert product.confirm(answer)["state"] == "replied"
    assert sales.command("inbox", session_id=other)["items"] == []
    assert sales.command("inbox", key)["letter"]["answer"] == "REVIEWED-RESULT"
    assert sales.confirm(sales.run("done", letter_id=key, version=4))["state"] == "done"
    assert sales.command("inbox")["items"] == []
    change = product.run("update", agent_id=role["agent_id"], version=1, paused=True)
    assert product.command("discard", change["discard"].split()[1])["discarded"]
    assert "error" in product.confirm(change)
    assert product.command("disconnect")["revoked"]
    assert not (product.home / "desk-link.json").exists()
    assert "error" in product.command("inbox")


def test_named_courier_is_optional_and_bound_to_the_current_project(tmp_path, lab, people):
    _, a, b = people
    source, dest = Desk(tmp_path, "sales"), Desk(tmp_path, "research")
    source.pair(lab, a)
    dest.pair(lab, b)
    target = dest.confirm(dest.run("create", **CARD))["role"]
    actor = source.confirm(
        source.run("create", **{**CARD, "name": "信使松果", "avatar": "35" * 128})
    )["role"]
    body = dict(
        agent_id=target["agent_id"],
        agent_version=target["version"],
        topic="确认范围",
        question="会话私有问题",
        from_agent_id=actor["agent_id"],
        from_agent_version=actor["version"],
    )
    assert "error" in source.run("delegate", **{**body, "from_agent_id": target["agent_id"]})
    assert "error" in source.run("delegate", **{**body, "from_agent_version": 9})
    original = source.sid
    source.sid = str(uuid.uuid4())
    assert "error" in source.run("delegate", **body)
    source.sid = original
    proposal = source.run("delegate", **body)
    assert "我的 Agent · 信使松果" in str(proposal) and actor["avatar"] not in str(proposal)
    assert not b.get("letters").json()["total"]
    sent = source.confirm(proposal)["letter"]
    assert "sender_avatar" not in sent
    visible = b.get("letters/" + sent["id"]).raise_for_status().json()
    assert visible["from_agent"] == actor["name"] and visible["sender_avatar"] == actor["avatar"]
    assert visible["target_avatar"] == CARD["avatar"] and "question" not in visible
    assert "sender_avatar" not in str(dest.command("inbox"))
    assert dest.command("inbox")["items"][0]["id"] == sent["id"]


def test_expired_preview_and_untrusted_event(tmp_path, lab, people):
    _, a, _ = people
    desk = Desk(tmp_path, "one")
    desk.pair(lab, a)
    p = desk.run("create", **CARD)
    file = next((desk.home / "plugin").glob("*/drafts/*/*.json"))
    file.write_text(json.dumps({**json.loads(file.read_bytes()), "expires": 0}))
    assert "error" in desk.confirm(p)
    assert desk.hook({"hook_event_name": "UserPromptSubmit", "prompt": p["confirm"]}) is None
    assert not a.get("agents").json()["agents"]
    assert (
        desk.hook(
            {
                "hook_event_name": "PostToolUse",
                "tool_name": "Skill",
                "tool_input": {"skill": "desk:confirm", "args": p["confirm"]},
                "tool_use_id": "fake",
                "tool_response": {"success": True, "commandName": "desk:confirm"},
            }
        )
        is None
    )
    assert "error" in desk.command("agent", session_id="not-a-session")
    assert desk.hook({"hook_event_name": "UserPromptSubmit", "prompt": "private"}) is None


def test_detailed_avatars_stay_local_until_approved(tmp_path, lab, people):
    _, member, peer = people
    plugin = Desk(tmp_path, "detailed")
    plugin.pair(lab, member)
    design = {"hair": "waves", "color": "violet", "glasses": "round", "item": "star"}
    for invalid in ({"hair": "unknown"}, {}, {**design, "prompt": "secret"}):
        assert "error" in plugin.run("avatar", design=invalid)
    assert "error" in plugin.run("avatar", pixels=["0z" * 32] * 64)
    pre = plugin.run("avatar", design=design, prompt="never publish these notes")
    assert "never publish" not in str(pre)
    assert pre["description"]["size"] == 64
    assert len(pre["description"]["preview"].splitlines()) == 16
    assert member.get("me").json()["avatar"] == member.me["avatar"]
    assert plugin.confirm(pre)["committed"] == "avatar"
    key = member.get("me").json()["avatar"]
    assert key == "look1-270000130"
    assert "error" in plugin.confirm(pre)
    role = plugin.confirm(plugin.run("create", **{**CARD, "avatar": {"design": design}}))["role"]
    assert role["avatar"] == key
    data = {"pixels": ["0G" * 32] * 64, "palette": ["abc345"] * 42}
    preview = plugin.run("avatar", **data)
    assert preview["description"]["pixels"] == data["pixels"]
    assert member.get("me").json()["avatar"] == key
    assert plugin.confirm(preview)["committed"] == "avatar"
    saved = member.get("me").json()["avatar"]
    assert saved == "".join(data["pixels"]) + "~" + "".join(data["palette"])
    assert peer.get("me").json()["avatar"] == peer.me["avatar"]
    assert member.get("agents").json()["agents"][0]["avatar"] == key


def test_local_avatar_and_independent_companions(tmp_path, lab, people):
    _, a, b = people
    plugin = Desk(tmp_path, "artist")
    plugin.pair(lab, a)
    assert plugin.command("avatar", "戴围巾的猫")["ready"]
    rows = ["0" * 16] * 16
    for invalid in [rows, rows[:-1], ["z" * 16] * 16, "11", ["1" * 17] * 16]:
        assert "error" in plugin.run("avatar", pixels=invalid)
    rows[5] = "0001aaaaaaa11000"
    preview = plugin.run("avatar", pixels=rows)
    assert preview["description"]["pixels"] == rows
    assert a.get("me").json()["avatar"] == a.me["avatar"]
    stale = plugin.run("avatar", pixels=rows)
    assert plugin.confirm(preview)["committed"] == "avatar"
    assert "error" in plugin.confirm(stale)
    assert a.get("me").json()["avatar"] == "".join(rows)
    assert b.get("me").json()["avatar"] == b.me["avatar"]
    fields = {k: v for k, v in CARD.items() if k != "avatar"}
    one = plugin.confirm(plugin.run("create", **fields))["role"]
    repeat = plugin.confirm(plugin.run("create", **fields))["role"]
    assert one == repeat and re.fullmatch("[0-9a-f]{256}", one["avatar"])
    two = plugin.confirm(plugin.run("create", **{**fields, "name": "调研员"}))["role"]
    changed = plugin.confirm(
        plugin.run("update", agent_id=one["agent_id"], version=one["version"], mission="答疑")
    )
    assert changed["role"]["avatar"] == one["avatar"]
    assert len({"".join(rows), one["avatar"], two["avatar"]}) == 3
    assert "online" not in one
