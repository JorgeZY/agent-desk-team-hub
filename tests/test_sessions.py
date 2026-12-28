"""Cross-session contract with real stdio servers and Claude-shaped tool call metadata."""

import asyncio
import json
import os
import secrets
import sys
import uuid
from contextlib import AsyncExitStack

import pytest
from conftest import action
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from test_agents import CARD
from test_mcp import ROOT

from client import routing, sessions
from client.__main__ import Connection


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    monkeypatch.setenv("TEAM_HUB_HOME", str(tmp_path / "desk"))
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "claude"))
    monkeypatch.delenv("CLAUDE_PROJECT_DIR", raising=False)
    for p in ("A", "B", "claude"):
        (tmp_path / p).mkdir()
    return tmp_path


def test_hook_one_shot_freshness_and_local_only(isolated, capsys):
    sid = str(uuid.uuid4())
    ctx = routing.local_session(sid, isolated / "A")
    assert routing.local_session(sid, isolated / "B")["tag"] != ctx["tag"]
    assert routing.proof(ctx["tag"], "https://one.invalid") != routing.proof(
        ctx["tag"], "https://two.invalid"
    )
    call = {
        "hook_event_name": "PreToolUse",
        "tool_name": "mcp__agent-desk__team_read",
        "session_id": sid,
        "tool_use_id": "toolu_test",
        "cwd": str(isolated / "A"),
        "tool_input": {"password": "private"},
    }
    routing.hook(call)
    path = routing.ticket_path(call["tool_use_id"])
    assert "private" not in path.read_text() and sid not in path.read_text()
    assert not routing.consume("other", "team_read")
    assert routing.consume("toolu_test", "team_read")["tag"] == ctx["tag"]
    assert not routing.consume("toolu_test", "team_read")
    routing.hook(call)
    assert not routing.consume("toolu_test", "team_reply")
    routing.hook(call)
    os.utime(path, (1, 1))
    assert not routing.consume("toolu_test", "team_read")
    routing.hook({**call, "agent_id": "child"})
    assert not path.exists()
    notice = routing.home() / "notices" / ctx["tag"]
    routing.private_write(notice, b"untrusted-message")
    prompt = {**call, "hook_event_name": "UserPromptSubmit"}
    routing.hook({**prompt, "session_id": str(uuid.uuid4())})
    assert capsys.readouterr().out == ""
    routing.hook(prompt)
    content = json.loads(capsys.readouterr().out)["hookSpecificOutput"]["additionalContext"]
    assert "team_inbox" in content and "untrusted" not in content
    routing.hook(prompt)
    assert capsys.readouterr().out == ""


def test_install_preserves_existing_desk_hooks(isolated):
    path = isolated / "claude" / "settings.json"
    original = {
        "theme": "dark",
        "hooks": {
            "PreToolUse": [
                {"matcher": "Bash", "hooks": [{"type": "command", "command": "existing-desk-hook"}]}
            ]
        },
    }
    path.write_text(json.dumps(original))
    sessions.install()
    sessions.install()
    result = json.loads(path.read_bytes())
    assert len(result["hooks"]["PreToolUse"]) == 2
    assert result["hooks"]["PreToolUse"][0] == original["hooks"]["PreToolUse"][0]
    assert len(list(path.parent.glob("*.bak"))) == 1
    sessions.install(remove=True)
    assert json.loads(path.read_bytes()) == original
    path.write_text("{invalid")
    with pytest.raises(ValueError):
        sessions.install()
    assert path.read_text() == "{invalid"


async def attach(stack, lab, token, context):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "client", "serve"],
        cwd=str(ROOT),
        env={
            "TEAM_HUB_URL": lab.url,
            "TEAM_HUB_TOKEN": token,
            "PYTHONUTF8": "1",
            "TEAM_HUB_HOME": os.environ["TEAM_HUB_HOME"],
            "CLAUDE_CODE_SESSION_ID": context["session"],
            "CLAUDE_PROJECT_DIR": context["project"],
        },
    )
    read, write = await stack.enter_async_context(stdio_client(params))
    session = await stack.enter_async_context(ClientSession(read, write))
    await session.initialize()
    return session


async def use(mcp, context, tool, *, fails=False, **args):
    call_id = "toolu_" + secrets.token_hex(16)
    if context:
        routing.issue({"tool_name": routing.PREFIX + tool, "tool_use_id": call_id}, context)
    result = await mcp.call_tool(tool, args, meta={"claudecode/toolUseId": call_id})
    text = result.content[0].text
    assert bool(result.isError) == fails, text
    if context:
        assert context["session"] not in text and context["tag"] not in text
        assert context["project"] not in text
    if not fails:
        return json.loads(text)


async def flow(lab, a, b, tmp_path):
    ta, tb = lab.token(a), lab.token(b)
    src = routing.local_session(str(uuid.uuid4()), tmp_path / "A")
    dest = routing.local_session(str(uuid.uuid4()), tmp_path / "B")
    cleared = routing.local_session(str(uuid.uuid4()), tmp_path / "B")
    other = routing.local_session(dest["session"], tmp_path / "A")
    async with AsyncExitStack() as stack:
        sender = await attach(stack, lab, ta, src)
        peer = await attach(stack, lab, tb, dest)
        # A stale launch environment without a fresh matching ticket cannot access the route.
        await use(peer, None, "create_agent", **CARD, fails=True)
        made = await use(peer, dest, "create_agent", **CARD)
        agent = made["agent"]
        assert agent["here"]
        agent_id = agent["agent_id"]
        assert json.loads(sessions.locator(agent_id).read_bytes())["session"] == dest["session"]
        assert (await use(peer, other, "my_agents"))["agents"][0]["here"] is False
        edit = {
            **CARD,
            "mission": "订单分页和边界处理",
            "version": 1,
            "paused": False,
            "agent_id": agent_id,
        }
        await use(peer, cleared, "update_agent", **edit, fails=True)
        current = (await use(peer, dest, "update_agent", **edit))["agent"]
        found = await use(sender, src, "team_find", keyword="边界处理")
        assert found["agents"][0]["agent_id"] == agent_id
        assert found["agents"][0]["version"] == current["version"] == 2
        data = {
            "agent_id": agent_id,
            "topic": "订单示例",
            "question": "如何识别末页？",
            "agent_version": current["version"],
            "client_id": secrets.token_hex(12),
        }
        await use(sender, None, "team_delegate", **data, fails=True)
        draft = await use(sender, src, "team_delegate", **data)
        letter = {"letter_id": draft["id"]}
        assert draft["state"] == "draft"
        sent = action(a, a.get("letters/" + draft["id"]).json(), "publish")
        assert (await use(peer, dest, "team_inbox"))["total"] == 0
        await use(peer, dest, "team_read", **letter, fails=True)
        waiting = asyncio.create_task(use(peer, dest, "team_inbox", wait_seconds=8))
        await asyncio.sleep(0.35)
        assert not waiting.done()
        action(b, sent, "accept")
        inbox = await asyncio.wait_for(waiting, timeout=12)
        assert inbox["items"][0]["id"] == draft["id"]
        for context in (cleared, other, None):
            assert (await use(peer, context, "team_list"))["items"] == []
            await use(peer, context, "team_read", **letter, fails=True)
        assert (await use(sender, src, "team_status", **letter))["picked_at"] is None
        request = (await use(peer, dest, "team_read", **letter))["letter"]
        assert request["mission"] == edit["mission"] and request["picked_at"]
        assert (await use(sender, src, "team_status", **letter))["picked_at"] == request[
            "picked_at"
        ]
        response = {
            "answer": "游标为空。",
            "version": request["version"],
            "draft_version": 0,
            **letter,
        }
        await use(peer, cleared, "team_reply", **response, fails=True)
        draft_answer = await use(peer, dest, "team_reply", **response)
        assert not (await use(sender, src, "team_inbox"))["items"]
        action(b, request, "release", draft_version=draft_answer["draft_version"])
        assert (await use(sender, src, "team_inbox"))["items"][0]["state"] == "replied"
        await use(sender, other, "team_read", **letter, fails=True)
        released = (await use(sender, src, "team_read", **letter))["letter"]
        assert released["answer"] == response["answer"]
        action(a, released, "done")
        assert not (await use(sender, src, "team_inbox"))["items"]
    return Connection(lab.url, tb), agent_id, dest


def test_mcp_delegation_wait_clear_and_resume(lab, people, isolated, monkeypatch):
    _, a, b = people
    config, agent_id, ctx = asyncio.run(flow(lab, a, b, isolated))
    calls = []
    monkeypatch.setattr(sessions.shutil, "which", lambda _: sys.executable)
    monkeypatch.setattr(sessions.subprocess, "call", lambda argv, cwd: calls.append((argv, cwd)))
    sessions.resume(config, agent_id)
    assert calls == [([sys.executable, "--resume", ctx["session"]], ctx["project"])]
    sessions.remember(agent_id, {**ctx, "project": str(isolated / "A")})
    with pytest.raises(ValueError):
        sessions.resume(config, agent_id)
    assert len(calls) == 1
