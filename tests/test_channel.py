"""The optional channel uses Claude's extension, outside the stock MCP notification union."""

import asyncio
import json
import os
import sys
import uuid

from conftest import action
from test_agents import register, session, task
from test_mcp import ROOT

from client import routing
from client.__main__ import Connection
from client.channel import NOTICE
from client.sessions import Sessions


async def wire(url, token, ctx, *, enabled):
    env = {
        **os.environ,
        "TEAM_HUB_URL": url,
        "TEAM_HUB_TOKEN": token,
        "PYTHONUTF8": "1",
        "CLAUDE_CODE_SESSION_ID": ctx["session"],
        "CLAUDE_PROJECT_DIR": ctx["project"],
    }
    child = await asyncio.create_subprocess_exec(
        sys.executable,
        "-m",
        "client",
        "serve",
        *(["--channel"] if enabled else []),
        cwd=ROOT,
        env=env,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
    )

    async def write(method, params, seq=None):
        msg = {"jsonrpc": "2.0", "method": method, "params": params}
        if seq is not None:
            msg["id"] = seq
        child.stdin.write(json.dumps(msg).encode() + b"\n")
        await child.stdin.drain()

    async def receive():
        line = await asyncio.wait_for(child.stdout.readline(), timeout=12)
        assert line
        return json.loads(line)

    try:
        await write(
            "initialize",
            {
                "protocolVersion": "2025-11-25",
                "capabilities": {},
                "clientInfo": {"name": "claude-code", "version": "test"},
            },
            1,
        )
        response = await receive()
        ext = response["result"]["capabilities"].get("experimental", {})
        assert ext == ({"claude/channel": {}} if enabled else {})
        await write("notifications/initialized", {})
        await write("tools/list", {}, 2)
        replies = [await receive() for _ in range(2 if enabled else 1)]
        assert any(m.get("id") == 2 and len(m["result"]["tools"]) == 11 for m in replies), replies
        if enabled:
            event = next(m for m in replies if m.get("method"))
            assert event == {
                "jsonrpc": "2.0",
                "method": "notifications/claude/channel",
                "params": {"content": NOTICE},
            }
            # Listing tools again must not re-emit a notice for the same batch.
            await write("tools/list", {}, 3)
            assert (await receive()).get("id") == 3
        await write("ping", {}, 4)
        assert (await receive()).get("id") == 4
    finally:
        child.stdin.close()
        try:
            assert await asyncio.wait_for(child.wait(), timeout=8) == 0
        except TimeoutError:
            child.kill()
            await child.wait()
            raise


def test_channel_is_optional_and_emits_no_external_text(lab, people, tmp_path, monkeypatch):
    _, a, b = people
    monkeypatch.setenv("TEAM_HUB_HOME", str(tmp_path / "isolated"))
    ctx = routing.local_session(str(uuid.uuid4()), tmp_path)
    token = lab.token(b)
    role = session(lab, token, routing.proof(ctx["tag"], lab.url))
    card = register(role)
    draft = a.post("letters", json=task(card)).json()
    action(b, action(a, draft, "publish"), "accept")
    Sessions(Connection(lab.url, token)).activate(ctx["tag"], enroll=True)
    asyncio.run(wire(lab.url, token, ctx, enabled=False))
    asyncio.run(wire(lab.url, token, ctx, enabled=True))
    assert b.get("letters/" + draft["id"]).json()["picked_at"] is None
