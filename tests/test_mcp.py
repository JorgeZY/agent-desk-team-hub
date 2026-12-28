"""Exercise the stdio entry point with the official MCP client and a real HTTP Hub."""

import asyncio
import json
import sys
from contextlib import AsyncExitStack
from pathlib import Path

import pytest
from conftest import action
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client

from client.__main__ import Connection, key, load

ROOT = Path(__file__).parents[1]


async def process(stack, lab, client):
    params = StdioServerParameters(
        command=sys.executable,
        args=["-m", "client", "serve"],
        cwd=str(ROOT),
        env={"TEAM_HUB_URL": lab.url, "TEAM_HUB_TOKEN": lab.token(client), "PYTHONUTF8": "1"},
    )
    read, write = await stack.enter_async_context(stdio_client(params))
    session = await stack.enter_async_context(ClientSession(read, write))
    await session.initialize()
    return session


async def invoke(session, name, **params):
    result = await session.call_tool(name, arguments=params)
    assert not result.isError, result.content[0].text
    return json.loads(result.content[0].text)


async def exchange(lab, a, b):
    async with AsyncExitStack() as stack:
        sender = await process(stack, lab, a)
        peer = await process(stack, lab, b)
        tools = await sender.list_tools()
        assert {t.name for t in tools.tools} == {
            "team_find",
            "team_prepare",
            "team_read",
            "team_reply",
            "team_status",
            "team_list",
            "create_agent",
            "update_agent",
            "my_agents",
            "team_delegate",
            "team_inbox",
        }
        found = await invoke(sender, "team_find", keyword="批量导出")
        assert b.me["id"] in {p["id"] for p in found["members"]}
        created = await invoke(
            sender,
            "team_prepare",
            recipient=b.me["id"],
            topic="客户演示",
            question="是否支持批量导出？",
        )
        args = {"letter_id": created["id"]}
        assert created["state"] == "draft"
        draft = a.get("letters/" + created["id"]).json()
        sent = action(a, draft, "publish")
        assert (await invoke(peer, "team_list"))["items"] == []
        assert (await peer.call_tool("team_read", arguments=args)).isError
        action(b, sent, "accept")
        request = (await invoke(peer, "team_read", **args))["letter"]
        result = await invoke(
            peer,
            "team_reply",
            **args,
            version=request["version"],
            draft_version=0,
            answer="可以展示 CSV。",
            source="演示环境说明",
        )
        assert (await invoke(sender, "team_read", **args))["letter"]["answer"] is None
        action(b, request, "release", draft_version=result["draft_version"])
        assert (await invoke(sender, "team_status", **args))["state"] == "replied"
        read = (await invoke(sender, "team_read", **args))["letter"]
        assert read["source"] == "演示环境说明"
        assert read["answer"] == "可以展示 CSV。"
        action(a, read, "done")


def test_stdio_roundtrip(lab, people):
    _, a, b = people
    asyncio.run(exchange(lab, a, b))


@pytest.mark.parametrize(
    "url",
    [
        "http://example.org",
        "https://abc@desk.org",
        "https://desk.org/path",
        "https://abc.test?x=1",
        "ftp://host",
    ],
)
def test_refuse_unsafe_origin(url):
    with pytest.raises(ValueError):
        Connection(url, "desk_" + "a" * 40)


def test_token_not_in_repr_or_public_path(monkeypatch, tmp_path):
    token = "desk_" + "a" * 40
    conn = Connection("https://team.example.com/", token)
    assert token not in repr(conn)
    with pytest.raises(ValueError):
        key("../../me")
    monkeypatch.setenv("TEAM_HUB_URL", "http://127.0.0.1:1234")
    monkeypatch.delenv("TEAM_HUB_TOKEN", raising=False)
    with pytest.raises(ValueError):
        load(tmp_path / "config")
