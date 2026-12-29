"""Opt-in Windows terminal test. No user profiles, physical ports or live model calls."""

import json
import os
import re
import shutil
import tempfile
import threading
import time
import uuid
from contextlib import ExitStack, contextmanager, suppress
from http.server import ThreadingHTTPServer
from pathlib import Path

import pytest
from desk_screen import lvgl, screen_bridge
from test_agents import CARD
from test_claude_cli import CLI, ROOT, Model
from test_desk_control import REPO, topics
from test_native_plugin import Desk

TOUCH = os.getenv("TEAM_HUB_DESK_TOUCH")
pytestmark = pytest.mark.skipif(
    os.name != "nt" or not CLI or not REPO or not TOUCH or os.getenv("TEAM_HUB_INTERACTIVE") != "1",
    reason="opt-in ConPTY test, see docs/HANDOFF.md",
)
ANSWER = "第一句本机私有答复。\n第二行数字 07。"
REF = "项目公开文档"
FAKE_KEY = "sk-ant-test-local-only"


def profile(base, desk):
    directories = {
        "HOME": "user",
        "USERPROFILE": "user",
        "CLAUDE_CONFIG_DIR": "config",
        "APPDATA": "roaming",
        "LOCALAPPDATA": "local",
        "TEMP": "tmp",
        "TMP": "tmp",
    }
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMDRIVE",
            "SYSTEMROOT",
            "PROGRAMFILES",
            "PROGRAMFILES(X86)",
            "PROGRAMDATA",
            "WINDIR",
            "PATH",
            "COMSPEC",
            "OS",
            "PATHEXT",
            "LANG",
            "PROCESSOR_ARCHITECTURE",
        }
    }
    for name, folder in directories.items():
        path = base / folder
        path.mkdir(parents=True, exist_ok=True)
        env[name] = str(path)
    env.update(
        TEAM_HUB_HOME=str(desk.home),
        ANTHROPIC_API_KEY=FAKE_KEY,
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
        DISABLE_AUTOUPDATER="1",
        ENABLE_TOOL_SEARCH="false",
        NO_PROXY="127.0.0.1,localhost",
        TERM="xterm-256color",
        CLAUDE_CODE_DISABLE_TERMINAL_TITLE="1",
        CLAUDE_CODE_DISABLE_BACKGROUND_TASKS="1",
    )
    settings = {
        "hasCompletedOnboarding": True,
        "theme": "dark",
        "numStartups": 20,
        "lastOnboardingVersion": "2.1.330",
        "customApiKeyResponses": {"approved": [FAKE_KEY[-20:]], "rejected": []},
    }
    (base / "config" / ".claude.json").write_text(json.dumps(settings), encoding="utf8")
    return env


def wait(check, timeout=35):
    until = time.monotonic() + timeout
    while not check():
        if time.monotonic() >= until:
            raise AssertionError("No matching response from the isolated terminal")
        time.sleep(0.1)


@contextmanager
def terminal(desk, env, plugin):
    import pyte
    from winpty import PtyProcess

    assert Path(CLI).is_absolute() and env["ANTHROPIC_BASE_URL"].startswith("http://127.0.0.1:")
    project = desk.root.resolve()
    assert project.parent.name.startswith("desk-wake-")
    assert project.parent.parent == Path(tempfile.gettempdir()).resolve()
    assert not any(project.iterdir())
    argv = [
        CLI,
        "--session-id",
        desk.sid,
        "--setting-sources",
        "user",
        "--strict-mcp-config",
        "--plugin-dir",
        str(plugin),
        "--tools",
        "Skill",
        "--permission-mode",
        "default",
        "--allowedTools",
        "Skill(desk:run *)",
        "--model",
        "sonnet",
        "--",
        "/desk:control on",
    ]
    proc = PtyProcess.spawn(argv, env=env, cwd=str(project), dimensions=(39, 124))
    screen = pyte.Screen(124, 39)
    stream = pyte.Stream(screen)

    def render():
        with suppress(EOFError, OSError):
            while data := proc.read(8192):
                stream.feed(data)

    def view():
        return "\n".join(screen.display)

    reader = threading.Thread(target=render, daemon=True)
    reader.start()
    try:
        # ConPTY may ask about the empty disposable project. No other prompt
        # receives any input, including Skill/tool permissions or model replies.
        wait(lambda: "trust this folder" in view() or "/desk:control on" in view())
        if "trust this folder" in view():
            time.sleep(0.5)
            assert project.parent.name in view() and project.name in view()
            if re.search("❯ +No, exit", view()):
                proc.write("\x1b[B")
            wait(lambda: re.search("❯ +Yes, I trust this folder", view()), 5)
            assert project.parent.name in view() and project.name in view()
            proc.write("\r")
        yield proc
    finally:
        if proc.isalive():
            with suppress(OSError, EOFError):
                proc.write("\x03")
                time.sleep(0.2)
                proc.write("\x03")
        # Claude can be closing its async listeners after both Ctrl-Cs.
        # WinPTY may see the child exit between isalive() and SIGTERM.
        reader.join(timeout=3)
        if proc.isalive():
            with suppress(ProcessLookupError, PermissionError):
                proc.terminate(force=True)
            wait(lambda: not proc.isalive(), timeout=5)
        reader.join(timeout=2)


class Responder:
    """Only the original conversation with a matching letter may read and preview it."""

    def __init__(self):
        self.calls = 0
        self.allowed = {}
        self.read = set()
        self.drafted = set()
        self.errors = []
        self.busy = threading.Event()
        self.resume = threading.Event()

    def __call__(self, req, server):
        server.tool = ""
        messages = json.dumps(req.get("messages", []), ensure_ascii=False)
        matches = re.findall(r"DESK_WAKE ([a-f0-9]{32})", messages)
        if not self.busy.is_set() and "SYNTHETIC_BUSY_REQUEST" in messages and not matches:
            self.busy.set()
            if not self.resume.wait(timeout=30):
                self.errors.append("unrelated model turn timed out")
            return
        if "DESK_RESULT " not in messages and not matches:
            return
        self.calls += 1
        try:
            result = getattr(server, "desk_result", None) or {}
            if not matches:
                assert result.get("enabled") is True
                return
            # The original enrollment turn must still be in this conversation.
            assert "/desk:control on" in messages or "本人在小屏确认开始" in messages
            key = matches[-1]
            assert key in self.allowed

            def ask(op, **data):
                server.tool = "Skill"
                server.use_id = "toolu_" + uuid.uuid4().hex
                server.result = None
                server.params = {
                    "skill": "desk:run",
                    "args": json.dumps({"op": op, "letter_id": key, **data}, ensure_ascii=False),
                }

            letter = result.get("letter", {})
            if letter.get("id") == key:
                assert key not in self.read
                question, notes = self.allowed[key]
                assert letter["picked_at"] and letter["question"] == question
                assert result["local_instructions"] == notes
                self.read.add(key)
                ask("reply", version=letter["version"], answer=ANSWER, source=REF)
            elif result.get("description", {}).get("letter_id") == key:
                assert result.get("local_preview") and result["description"]["op"] == "reply"
                assert key in self.read and key not in self.drafted
                self.drafted.add(key)
            else:
                assert key not in self.read
                ask("read")
        except (KeyError, AssertionError) as exc:
            self.errors.append(str(exc))


@contextmanager
def model(env):
    with ThreadingHTTPServer(("127.0.0.1", 0), Model) as server:
        server.plugin = True
        server.use_id = ""
        server.tool = ""
        server.result = None
        server.dispatch = Responder()
        env["ANTHROPIC_BASE_URL"] = f"http://127.0.0.1:{server.server_port}"
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server.dispatch
        finally:
            server.shutdown()
            thread.join(timeout=5)


def queue_while_busy(device, touch, sender, proc, actor, letter):
    # Simulate unrelated work in the disposable terminal before the first tap.
    # The incoming request never travels through the terminal input stream.
    key = letter["id"]
    try:
        proc.write("SYNTHETIC_BUSY_REQUEST")
        time.sleep(0.35)
        proc.write("\r")
        device.wait(actor.busy.is_set, timeout=15)
        handle = device.button(letter, "queue")
        touch.select(device, letter)
        touch.press(device, handle, "start")
        device.wait(lambda: device.row(letter)["op"]["action"] == "queued")
        assert sender.run("status", letter_id=key)["state"] == "open"
        assert not actor.read and not actor.drafted
    finally:
        actor.resume.set()


def test_two_interactive_sessions(lab, people):
    _, alice, bob = people
    with (
        tempfile.TemporaryDirectory(prefix="desk-wake-", ignore_cleanup_errors=True) as tmp,
        ExitStack() as stack,
    ):
        root = Path(tmp)
        plugin = root / "desk"
        shutil.copytree(ROOT / "plugins/desk", plugin)
        sender = Desk(root, "sender")
        sender.pair(lab, alice)
        targets = [Desk(root, "one"), Desk(root, "two")]
        targets[0].pair(lab, bob, True)
        topics(bob)
        targets[1].home = targets[0].home
        profiles = [profile(root / str(i), desk) for i, desk in enumerate(targets)]
        roles = []
        for i, name in [(0, "Alpha"), (0, "Another"), (1, "Beta")]:
            desk = targets[i]
            notes = "TEST_LOCAL_NOTES_" + name
            preview = desk.run("create", **{**CARD, "name": name}, instructions=notes)
            roles.append((i, desk.confirm(preview)["role"], notes))

        device = stack.enter_context(screen_bridge(REPO, targets[0], profiles))
        touch = stack.enter_context(lvgl(TOUCH))
        models, terminals = [], []
        for desk, env in zip(targets, profiles, strict=True):
            actor = stack.enter_context(model(env))
            models.append(actor)
            terminals.append(stack.enter_context(terminal(desk, env, plugin)))
            wait(lambda actor=actor: actor.calls > 0)
            assert not actor.errors, actor.errors
        cases = []
        for n, (index, role, notes) in enumerate(roles):
            question = f"TEST_BODY_{n}"
            letter = sender.confirm(
                sender.run(
                    "delegate",
                    agent_id=role["agent_id"],
                    agent_version=role["version"],
                    topic="Same title",
                    question=question,
                )
            )["letter"]
            models[index].allowed[letter["id"]] = (question, notes)
            cases.append((index, letter))
        device.tick(refresh=True)
        for _, letter in cases:
            device.button(letter, "start", timeout=16)
        assert [m.calls for m in models] == [1, 1]

        for i, (index, letter) in enumerate(cases):
            key = letter["id"]
            actor, other = models[index], models[1 - index]
            idle = other.calls
            if i == 0:
                queue_while_busy(device, touch, sender, terminals[index], actor, letter)
            else:
                start = device.button(letter, "start")
                touch.select(device, letter)
                touch.press(device, start, "start")
            device.wait(
                lambda key=key, actor=actor, other=other: (
                    key in actor.drafted or actor.errors or other.errors
                ),
                timeout=40,
            )
            assert not actor.errors and not other.errors, (actor.errors, other.errors)
            device.tick(refresh=True)
            review = device.button(letter, "review", timeout=20)
            touch.select(device, letter)
            touch.press(device, review, "review")
            draft = device.wait(lambda: device.frame["team"]["feed"].get("review"))
            touch.show(device)
            touch.tap(232, 242)
            touch.tap(390, 242)
            assert draft["answer"] == ANSWER and draft["source"] == REF
            assert sender.run("read", letter_id=key)["letter"]["answer"] is None
            assert other.calls == idle
            calls = actor.calls
            touch.press(device, draft["send"], "send", 232, 242)
            device.wait(lambda letter=letter: device.row(letter)["stage"] == "replied")
            result = sender.run("read", letter_id=key)["letter"]
            assert (result["answer"], result["source"]) == (ANSWER, REF)
            assert (actor.calls, other.calls) == (calls, idle)
        assert [len(m.drafted) for m in models] == [2, 1]
