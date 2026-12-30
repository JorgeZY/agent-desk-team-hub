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
from handoff_client import draft_proof, read_accepted
from test_agents import CARD, session
from test_claude_cli import CLI, ROOT, Model, fake_model  # noqa: F401
from test_desk_control import REPO, topics
from test_guardrails import run_hook
from test_handoff import await_button, click
from test_native_plugin import Desk
from test_plugin import pair
from test_session_hooks import ASK, INTERACTIVE
from test_watch import decide, send

from client import routing

TOUCH = os.getenv("TEAM_HUB_DESK_TOUCH")
pytestmark = pytest.mark.skipif(
    os.name != "nt" or not CLI or os.getenv("TEAM_HUB_INTERACTIVE") != "1",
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
def terminal(desk, env, plugin, *, question=False, command=None, allow_write=False):
    import pyte
    from winpty import PtyProcess

    assert Path(CLI).is_absolute() and env["ANTHROPIC_BASE_URL"].startswith("http://127.0.0.1:")
    project = desk.root.resolve()
    assert project.parent.name.startswith("desk-wake-")
    assert project.parent.parent == Path(tempfile.gettempdir()).resolve()
    assert not any(project.iterdir())
    initial = command or ("HUB_LOCAL_QUESTION" if question else "/hub:control on")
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
        "AskUserQuestion" if question else ("Skill,Write" if allow_write else "Skill"),
        "--permission-mode",
        "default",
        *([] if question else ["--allowedTools", "Skill(hub:run *)"]),
        *(["Write", "Edit"] if allow_write else []),
        "--model",
        "sonnet",
        "--",
        initial,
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
        wait(lambda: "trust this folder" in view() or initial in view())
        if "trust this folder" in view():
            time.sleep(0.5)
            assert project.parent.name in view() and project.name in view()
            if re.search("❯ +No, exit", view()):
                proc.write("\x1b[B")
            wait(lambda: re.search("❯ +Yes, I trust this folder", view()), 5)
            assert project.parent.name in view() and project.name in view()
            proc.write("\r")
        proc.terminal_view = view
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
        self.notices = []
        self.errors = []
        self.busy = threading.Event()
        self.resume = threading.Event()

    def __call__(self, req, server):
        server.tool = ""
        messages = json.dumps(req.get("messages", []), ensure_ascii=False)
        # Real Claude replays earlier notices in later user-approved turns.
        # A previous notice must not mask a more recent wake in the transcript.
        if messages.rfind("HUB_NOTICE") > messages.rfind("HUB_WAKE"):
            self.notices.append(messages)
            return
        matches = re.findall(r"HUB_WAKE ([a-f0-9]{32})", messages)
        if not self.busy.is_set() and "SYNTHETIC_BUSY_REQUEST" in messages and not matches:
            self.busy.set()
            if not self.resume.wait(timeout=30):
                self.errors.append("unrelated model turn timed out")
            return
        if "HUB_RESULT " not in messages and not matches:
            return
        self.calls += 1
        try:
            result = getattr(server, "desk_result", None) or {}
            if not matches:
                assert result.get("enabled") is True
                return
            # The original enrollment turn must still be in this conversation.
            assert any(s in messages for s in ("/hub:control on", "已在当前终端授权网页交办"))
            key = matches[-1]
            assert key in self.allowed

            def ask(op, **data):
                server.tool = "Skill"
                server.use_id = "toolu_" + uuid.uuid4().hex
                server.result = None
                server.params = {
                    "skill": "hub:run",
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


@pytest.mark.skipif(not REPO, reason="requires the local Bridge")
def test_unpaired_terminal_answers_question(fake_model):  # noqa: F811
    with tempfile.TemporaryDirectory(prefix="desk-wake-", ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        desk = Desk(root, "unpaired")
        env = profile(root / "profile", desk)
        env["ANTHROPIC_BASE_URL"] = f"http://127.0.0.1:{fake_model.server_port}"
        fake_model.plugin = True
        fake_model.tool = "AskUserQuestion"
        fake_model.params = ASK["tool_input"]
        fake_model.use_id = "toolu_" + uuid.uuid4().hex
        fake_model.result = None
        with screen_bridge(REPO, desk, [env]) as device:
            device.tick(report=INTERACTIVE)
            with terminal(desk, env, ROOT / "plugins/hub", question=True):

                def awaiting_answer():
                    device.tick(report=INTERACTIVE)
                    return device.frame.get("interactions") or fake_model.result

                wait(awaiting_answer, timeout=22)
                assert not fake_model.result, fake_model.result
                (item,) = device.frame["interactions"]
                assert item["kind"] == "question"
                device.tick(f"interaction {item['id']} answer 2\n", report=INTERACTIVE)
                wait(lambda: fake_model.result is not None)
                assert "红色" in json.dumps(fake_model.result, ensure_ascii=False)
                assert not device.device.interactions.display_entries()

                # After the synchronous question hook has exited, only the real
                # interactive Claude process can renew this quiet session.
                def completed():
                    return any(s and s["state"] == "done" for s in device.store.slots)

                wait(completed, timeout=8)
                with device.store.lock:
                    current = next(s for s in device.store.slots if s)
                    current["seen"] -= 121
                    assert device.store.snapshot()["sessions"][device.store.slots.index(current)][
                        "connected"
                    ]


@pytest.mark.skipif(not REPO or not TOUCH, reason="requires the Bridge and LVGL simulator")
def test_two_interactive_sessions(lab, people, monkeypatch):
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    _, alice, bob = people
    with (
        tempfile.TemporaryDirectory(prefix="desk-wake-", ignore_cleanup_errors=True) as tmp,
        ExitStack() as stack,
    ):
        root = Path(tmp)
        plugin = root / "hub"
        shutil.copytree(ROOT / "plugins/hub", plugin)
        sender = Desk(root, "sender")
        sender.pair(lab, alice)
        targets = [Desk(root, "one"), Desk(root, "two")]
        targets[0].pair(lab, bob, True)
        topics(bob)
        targets[1].home = targets[0].home
        profiles = [profile(root / str(i), desk) for i, desk in enumerate(targets)]
        for env in profiles:
            env["TEAM_HUB_ALLOW_MODEL_CONTEXT"] = "1"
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
            # Count only explicit web/touch starts. Idle notices are exercised below.
            assert not desk.command("watch", "off")["enabled"]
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
            elif i == 1:
                # The same terminal can take the next task from the web with no
                # additional slash command, then finish it on the touchscreen.
                click(bob, key, await_button(bob, key)).raise_for_status()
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
            progress = bob.get("letters/" + key).raise_for_status().json()
            assert progress["state"] == "accepted" and progress["picked_at"]
            assert "handoff" not in progress and ANSWER not in str(progress)
            # Let the real Bridge worker refresh on its normal schedule.
            review = device.button(letter, "review", timeout=20)
            touch.select(device, letter)
            touch.press(device, review, "review")
            draft = device.wait(lambda: device.frame["team"]["feed"].get("review"))
            touch.show(device)
            touch.tap(232, 242)
            touch.tap(390, 242)
            assert draft["answer"] == ANSWER and draft["source"] == REF
            assert sender.command("inbox", key)["letter"]["answer"] is None
            assert other.calls == idle
            calls = actor.calls
            touch.press(device, draft["send"], "send", 232, 242)
            device.wait(lambda letter=letter: device.row(letter)["stage"] == "replied")
            progress = bob.get("letters/" + key).raise_for_status().json()
            assert progress["state"] == "replied" and ANSWER not in str(progress)
            # The sender checks again in a new user turn after publication.
            result = sender.command("inbox", key)["letter"]
            assert (result["answer"], result["source"]) == (ANSWER, REF)
            assert (actor.calls, other.calls) == (calls, idle)
        assert [len(m.drafted) for m in models] == [2, 1]


def test_browser_start_on_real_terminal_without_bridge(lab, people):
    """A browser click wakes the enrolled terminal, never publishes the resulting preview."""
    _, alice, bob = people
    with tempfile.TemporaryDirectory(prefix="desk-wake-", ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        receiver = Desk(root, "web")
        receiver.pair(lab, bob)
        notes = "LOCAL_ONLY"
        role = receiver.confirm(receiver.run("create", **CARD, instructions=notes))["role"]
        sender = session(lab, pair(lab, alice)["token"], "a" * 64)
        key = send(sender, role)
        env = profile(root / "profile", receiver)
        env["TEAM_HUB_ALLOW_MODEL_CONTEXT"] = "1"
        with model(env) as actor:
            actor.allowed[key] = ("ABCD-secret", notes)
            with terminal(receiver, env, ROOT / "plugins/hub"):
                wait(lambda: actor.calls > 0)
                button = await_button(bob, key)
                assert not (receiver.home / "desk-link.json").exists()
                click(bob, key, button).raise_for_status()
                try:
                    wait(lambda: key in actor.drafted or actor.errors, timeout=22)
                except AssertionError:
                    progress = bob.get("letters/" + key).json()
                    pytest.fail(
                        f"phase={progress['state']} read={bool(progress['picked_at'])} "
                        f"calls={actor.calls} notices={len(actor.notices)} "
                        f"received={len(actor.read)} queued={bool(progress.get('handoff', {}).get('queued_until'))}"
                    )
                assert not actor.errors
                assert all("HUB_WAKE" not in notice for notice in actor.notices)
                assert actor.read == actor.drafted == {key}
                letter = sender.post("letters/" + key + "/read").json()
                assert letter["state"] == "accepted" and letter["picked_at"]
                assert letter["answer"] is None and ANSWER not in bob.get("letters/" + key).text


def test_two_idle_terminals_receive_only_their_own_notice(lab, people, monkeypatch):
    """Real Claude Code processes, no display, no keyboard input after startup."""
    _, alice, bob = people
    with (
        tempfile.TemporaryDirectory(prefix="desk-wake-", ignore_cleanup_errors=True) as tmp,
        ExitStack() as stack,
    ):
        root = Path(tmp)
        plugin = root / "hub"
        shutil.copytree(ROOT / "plugins/hub", plugin)
        sender = Desk(root, "sender")
        receiver = Desk(root, "receiver")

        # Provision each disposable route before launching the terminal. During
        # the test drive state changes over HTTP, never through a second host
        # process that tries to inherit the live terminal's plugin grants.
        def provision(person, desk):
            config = desk.pair(lab, person)
            assert desk.command("watch", "on")["registered"]
            with monkeypatch.context() as patch:
                patch.setenv("TEAM_HUB_HOME", str(desk.home))
                tag = routing.local_session(desk.sid, desk.root)["tag"]
            return session(lab, config["token"], routing.proof(tag, config["url"]))

        sender_api = provision(alice, sender)
        receiver_api = provision(bob, receiver)
        role = receiver.confirm(receiver.run("create", **CARD))["role"]
        case = sender.confirm(
            sender.run(
                "delegate",
                agent_id=role["agent_id"],
                agent_version=role["version"],
                topic="UNTRUSTED_TITLE",
                question="UNTRUSTED_BODY",
            )
        )
        assert case["watching"]
        key = case["letter"]["id"]
        actors = []
        for desk in (sender, receiver):
            run_hook(desk, "session", "SessionEnd", reason="exit")
            env = profile(root / desk.sid, desk)
            actor = stack.enter_context(model(env))
            actors.append(actor)
            stack.enter_context(terminal(desk, env, plugin, command="/hub:watch status"))
            wait(lambda actor=actor: actor.calls > 0)
            assert not actor.errors, actor.errors
        author, target = actors
        wait(lambda: target.notices)
        assert len(target.notices) == 1 and "新问题待确认" in target.notices[0]
        assert not author.notices
        assert sender_api.get(f"plugin/{key}/envelope").json()["state"] == "open"
        decide(receiver_api, key, "accept", 2)
        read_accepted(receiver_api, key)
        receiver_api.post(
            f"plugin/{key}/reply",
            json={
                **draft_proof(receiver_api, key),
                "answer": "PRIVATE_RESPONSE",
                "draft_version": 0,
            },
        ).raise_for_status()
        wait(lambda: author.notices)
        assert len(author.notices) == 1 and "收到答复" in author.notices[0]
        assert sender_api.get(f"plugin/{key}/envelope").json()["state"] == "replied"
        decide(sender_api, key, "done", 4)
        wait(lambda: len(target.notices) >= 2)
        assert "标记完成" in target.notices[-1]
        assert len(author.notices) == 1
        for notice in author.notices + target.notices:
            assert "HUB_NOTICE" in notice and "/hub:inbox" in notice
            assert not any(
                s in notice
                for s in (
                    "HUB_WAKE",
                    key,
                    "UNTRUSTED_TITLE",
                    "UNTRUSTED_BODY",
                    "PRIVATE_RESPONSE",
                )
            )
