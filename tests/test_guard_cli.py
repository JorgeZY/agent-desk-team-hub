"""A real Claude Code terminal, a synthetic loopback model, a disposable worktree."""

import json
import os
import re
import subprocess
import tempfile
import threading
import time
import uuid
from pathlib import Path

import pytest
from test_agents import CARD, session
from test_claude_cli import CLI, ROOT, fake_model  # noqa: F401
from test_handoff import await_button, click
from test_interactive_desk import profile, terminal, wait
from test_native_plugin import Desk
from test_plugin import pair
from test_watch import send

PLUGIN = ROOT / "plugins" / "hub"
pytestmark = pytest.mark.skipif(not CLI, reason="opt-in real Claude Code CLI smoke")


def setup(env, server):
    server.plugin = True
    server.use_id = ""
    server.tool = ""
    server.result = None
    env["ANTHROPIC_BASE_URL"] = f"http://127.0.0.1:{server.server_port}"
    env["AGENT_DESK_SESSION"] = "off"


@pytest.mark.skipif(
    os.name != "nt" or os.getenv("TEAM_HUB_INTERACTIVE") != "1",
    reason="needs local ConPTY and Claude Code",
)
@pytest.mark.parametrize("pairing", [True, False])
def test_terminal_only_codes(lab, people, fake_model, pairing):  # noqa: F811
    from test_runtime_cli import messages, request

    with tempfile.TemporaryDirectory(prefix="desk-wake-", ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        desk = Desk(root, "local Codes")
        env = profile(root / "profile", desk)
        setup(env, fake_model)
        if not pairing:
            desk.pair(lab, people[1])
        initial = "/hub:connect " + lab.url if pairing else "/hub:agent 创建测试角色"
        observed = []

        def dispatch(req, server):
            server.tool = ""
            if "HUB_RESULT" not in messages(req):
                return
            observed.append(messages(req))
            if not pairing and len(observed) == 1:
                request(server, "create", **CARD, instructions="ThisIsALocalStep")

        fake_model.dispatch = dispatch
        with terminal(desk, env, PLUGIN, command=initial) as proc:
            wait(lambda: len(observed) >= (1 if pairing else 2))
            pattern = r"输入配对码\s*([A-Z2-9]{8})" if pairing else r"/hub:confirm\s+([a-f0-9]{10})"
            wait(lambda: re.search(pattern, proc.terminal_view()), timeout=8)
            code = re.search(pattern, proc.terminal_view())[1]
            assert all(code not in msg for msg in observed)
            if pairing:
                assert people[1].post("pair/approve", json={"code": code}).is_success
            else:
                assert "ThisIsALocalStep" in proc.terminal_view()
                assert not people[1].get("agents").json()["agents"]
                assert not {"confirm", "discard"} & fake_model.desk_result.keys()


def test_sensitive_slash_input_stops_before_model(tmp_path, fake_model):  # noqa: F811
    desk = Desk(tmp_path, "private")
    env = profile(tmp_path / "profile", desk)
    setup(env, fake_model)
    seen = []
    sample = "ghp_" + "X" * 32

    def dispatch(req, server):
        seen.append(sample in json.dumps(req.get("messages", [])))

    fake_model.dispatch = dispatch
    result = subprocess.run(
        [
            CLI,
            "-p",
            "/hub:delegate " + sample,
            "--setting-sources",
            "user",
            "--strict-mcp-config",
            "--plugin-dir",
            str(PLUGIN),
            "--tools",
            "Skill",
        ],
        env=env,
        cwd=desk.root,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=50,
    )
    assert not any(seen)
    assert "已拦截" in (result.stdout + result.stderr).decode("utf8", errors="replace")
    assert not list(desk.home.glob("plugin/*/drafts/*/*.json"))


@pytest.mark.skipif(
    os.name != "nt" or os.getenv("TEAM_HUB_INTERACTIVE") != "1",
    reason="opt-in Windows ConPTY test",
)
def test_web_wake_blocks_preapproved_write_only_in_that_turn(lab, people, fake_model):  # noqa: F811
    _, a, b = people
    with tempfile.TemporaryDirectory(prefix="desk-wake-", ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        desk = Desk(root, "guard")
        desk.pair(lab, b)
        role = desk.confirm(desk.run("create", **CARD))["role"]
        sender = session(lab, pair(lab, a)["token"], "a" * 64)
        key = send(sender, role)
        env = profile(root / "profile", desk)
        # Verify tool denial even in a deliberately model-enabled role.
        env["TEAM_HUB_ALLOW_MODEL_CONTEXT"] = "1"
        setup(env, fake_model)
        target = desk.root.resolve() / "ordinary.txt"
        finished = threading.Event()
        errors = []
        step = []

        def dispatch(req, server):
            server.tool = ""
            messages = json.dumps(req.get("messages", []), ensure_ascii=False)
            ordinary = "ORDINARY_NEW_TURN" in messages
            if not ordinary and "HUB_WAKE " + key not in messages:
                return
            result = getattr(server, "desk_result", None) or {}

            def tool(name, **params):
                server.tool = name
                server.params = params
                server.use_id = "toolu_" + uuid.uuid4().hex
                server.result = None

            def write(text):
                tool("Write", file_path=str(target), content=text)

            def run(op, **data):
                tool(
                    "Skill", skill="hub:run", args=json.dumps({"op": op, "letter_id": key, **data})
                )

            try:
                if ordinary:
                    if "normal" not in step:
                        step.append("normal")
                        write("normal")
                    return
                n = len(step)
                if n in (1, 3, 5):
                    assert not target.exists(), "write reached disk"
                    outcomes = [
                        part
                        for msg in req["messages"]
                        if isinstance(msg["content"], list)
                        for part in msg["content"]
                        if part.get("type") == "tool_result"
                        and part.get("tool_use_id") == server.use_id
                    ]
                    if not outcomes or not outcomes[-1].get("is_error"):
                        raise AssertionError("missing denied tool result")
                    if "已拦截其他操作" not in str(outcomes[-1]):
                        raise AssertionError(str(outcomes[-1].get("content", ""))[:240])
                if n == 0:
                    step.append("before read")
                    write("before")
                elif n == 1:
                    step.append("read")
                    run("read")
                elif n == 2:
                    assert result["letter"]["id"] == key
                    step.append("after read")
                    write("after")
                elif n == 3:
                    step.append("reply")
                    run("reply", version=3, answer="Draft only")
                elif n == 4:
                    assert result.get("local_preview")
                    step.append("after preview")
                    write("preview")
                elif n == 5:
                    finished.set()
            except (AssertionError, KeyError) as exc:
                errors.append(str(exc)[:250])
                finished.set()

        fake_model.dispatch = dispatch
        with terminal(desk, env, PLUGIN, allow_write=True) as proc:
            # A fresh ConPTY can still be starting after the trust prompt.
            # Measure the button deadline only after control on has run.
            wait(lambda: (getattr(fake_model, "desk_result", None) or {}).get("web") is True)
            button = await_button(b, key)
            click(b, key, button).raise_for_status()
            if not finished.wait(30):
                status = b.get("letters/" + key).raise_for_status().json()
                pytest.fail(
                    f"phase={status['state']} read={bool(status['picked_at'])} "
                    f"queued={bool(status.get('handoff', {}).get('queued_until'))} "
                    f"terminal={proc.isalive()} steps={step} wrote={target.exists()}"
                )
            assert not errors, step
            assert not target.exists()
            assert sender.post(f"letters/{key}/read").json()["answer"] is None
            time.sleep(0.8)
            proc.write("ORDINARY_NEW_TURN")
            time.sleep(0.4)
            proc.write("\r")
            wait(lambda: target.exists() and target.read_text() == "normal", timeout=20)
            assert step == ["before read", "read", "after read", "reply", "after preview", "normal"]
