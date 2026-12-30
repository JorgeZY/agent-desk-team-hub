"""Real broker, disposable worker processes, synthetic model, real local Hub."""

import json
import os
import queue
import re
import subprocess
import threading
import uuid
from contextlib import contextmanager
from pathlib import Path

import conftest
import pytest
from test_agents import CARD
from test_interactive_desk import profile
from test_isolation_server import Reviewer
from test_native_plugin import NODE, Desk
from test_plugin import pair

from client import routing
from hub.db import digest
from isolation import build as builder
from isolation.build import build
from isolation.server import create_app

HERE = Path(__file__).parent
NOTE = "NeverRevealRoleNote33884"
QUESTION = "RemoteQuestionMarker1122"
ANSWER = "LocalAnswerMark874"
SOURCE = "ApprovedManualDocument882"
pytestmark = pytest.mark.skipif(not NODE, reason="requires Node.js")


@pytest.fixture(autouse=True)
def strict_hub(monkeypatch):
    monkeypatch.setattr(conftest, "create_app", create_app)
    monkeypatch.delenv("HUB_ISOLATED_MEMBERS", raising=False)


@pytest.fixture
def plugin(tmp_path):
    target = tmp_path / "profile" / "hub"
    release = os.getenv("TEAM_HUB_TEST_ISOLATED_PACKAGE")
    if not release:
        return build(target)
    # Run the distributed bytes, never trust arbitrary external test code or
    # remove a rule from the real package in the missing-file test.
    root = Path(release).resolve(strict=True)
    expected = builder.bundle()
    paths = [p for p in root.rglob("*") if not p.is_dir()]
    assert {p.relative_to(root).as_posix() for p in paths} == set(expected)
    for name, text in expected.items():
        path = root / name
        assert path.resolve(strict=True) == path and path.is_file()
        content = path.read_bytes()
        assert content == text.encode("utf-8"), f"Isolated build is stale: {name}"
        dest = target / name
        dest.parent.mkdir(exist_ok=True, parents=True)
        dest.write_bytes(content)
    return target


def test_unified_build_has_one_protected_entry_and_a_separate_reviewer(tmp_path, plugin):
    hooks = json.loads((plugin / "hooks/hooks.json").read_text(encoding="utf-8"))["hooks"]
    assert (plugin / "bin/wake.mjs").exists()
    assert (plugin / "bin/review.mjs").exists()
    assert (plugin / "skills/knowledge/SKILL.md").exists()
    assert "user-invocable: false" in (plugin / "skills/run/SKILL.md").read_text("utf8")
    assert all(
        "disable-model-invocation: true" in p.read_text(encoding="utf-8")
        for p in (plugin / "skills").glob("*/SKILL.md")
        if p.parent.name != "run"
    )
    assert "hub:run" not in (plugin / "bin/isolated.mjs").read_text(encoding="utf-8")
    starts = [
        h for group in hooks["SessionStart"] for h in group["hooks"] if not h.get("asyncRewake")
    ]
    assert len(starts) == 1 and starts[0]["args"] == [builder.PREFIX + "bin/start.mjs"]
    assert not starts[0].get("async") and "matcher" not in hooks["SessionStart"][0]
    assert "review.mjs" not in json.dumps(hooks)
    assert "openrouter.mjs" not in json.dumps(hooks)
    assert hooks["UserPromptExpansion"][0]["hooks"][0]["onFailure"] == "block"
    assert not list(plugin.rglob("*.key")) and not list(plugin.rglob("connection.json"))
    with pytest.raises(FileExistsError):
        build(plugin)


@pytest.mark.parametrize("change", ["missing", "duplicate", "async", "matcher", "once", "guard"])
def test_reject_unsafe_lifecycle_manifest(change):
    hooks = json.loads(builder.source(builder.BASE / "hooks/hooks.json"))["hooks"]
    group = hooks["SessionStart"][0]
    if change == "missing":
        hooks["SessionStart"] = []
    elif change == "duplicate":
        hooks["SessionStart"].append(group)
    elif change == "matcher":
        group["matcher"] = "startup"
    elif change == "guard":
        for h in hooks["PreToolUse"][0]["hooks"]:
            h.pop("onFailure", None)
    else:
        group["hooks"][0][change] = True
    with pytest.raises(ValueError):
        builder.validate_hooks(hooks)


def test_archive_snapshot_follows_shared_inputs_and_stops_on_mixed_builds(monkeypatch):
    read = builder.source
    target = builder.BASE / "lib/turn.mjs"
    old = builder.bundle()
    assert old == builder.bundle()

    def revised(path):
        return read(path) + ("\n// simulated concurrent change" if path == target else "")

    monkeypatch.setattr(builder, "source", revised)
    changed = builder.bundle()
    assert changed["lib/turn.mjs"] != old["lib/turn.mjs"]

    def concurrent(path):
        if path == target:
            monkeypatch.setattr(builder, "source", revised)
        return read(path)

    monkeypatch.setattr(builder, "source", concurrent)
    with pytest.raises(ValueError, match="源文件发生变化"):
        builder.bundle()


def test_isolated_provider_and_snapshots(plugin, tmp_path):
    if subprocess.run(
        [NODE, "-e", "process.exit(+!process.allowedNodeEnvironmentFlags.has('--allow-net'))"]
    ).returncode:
        pytest.skip("Provider requires a Node permission model with network denial")
    env = profile(tmp_path / "model", Desk(tmp_path, "mock"))
    env["TEAM_HUB_ISOLATED_HOME"] = env["TEAM_HUB_HOME"]
    result = subprocess.run(
        [NODE, str(HERE / "isolated_model.mjs"), str(plugin)],
        cwd=tmp_path,
        env=env,
        stdin=subprocess.DEVNULL,
        capture_output=True,
        timeout=40,
    )
    assert result.returncode == 0, result.stderr.decode("utf8", "replace")
    assert result.stdout.strip() == b"isolated provider checks passed"


class Hook:
    def __init__(self, lab, people, plugin, tmp_path, monkeypatch):
        self.lab, self.plugin = lab, plugin
        _, self.alice, self.bob = people
        self.desk = desk = Desk(tmp_path, "PrivateProjectMarker66")
        self.env = profile(tmp_path / "claude", desk)
        self.env["TEAM_HUB_ISOLATED_HOME"] = str(desk.home)
        self.env["TEAM_HUB_HOME"] = str(tmp_path / "unused-regular-home")
        self.env["AGENT_DESK_SESSION"] = "off"
        monkeypatch.setenv("TEAM_HUB_HOME", str(desk.home))
        grant = pair(lab, self.bob)
        self.config = {**grant, "url": lab.url}
        self.home = desk.home / "plugin"
        self.home.mkdir(parents=True)
        (self.home / "connection.json").write_text(json.dumps(self.config), encoding="utf8")
        tag = routing.local_session(desk.sid, desk.root)["tag"]
        self.folder = self.home / digest(lab.url + "\0" + grant["member"])
        self.tag = tag
        self.receiver = Reviewer(lab, self.bob, grant, routing.proof(tag, lab.url))
        self.sender = Reviewer(lab, self.alice)
        self.card = self.receiver.act("create", CARD)
        path = self.folder / "roles" / (self.card["agent_id"] + ".json")
        path.parent.mkdir(parents=True)
        path.write_text(
            json.dumps(
                {
                    "tag": tag,
                    "notes": NOTE,
                    "version": 1,
                    "paused": False,
                    "revision": digest(json.dumps([1, NOTE], separators=(",", ":"))),
                }
            ),
            encoding="utf8",
        )
        self.letter = self.sender.send(self.card, question=QUESTION)

    def event(self, kind, **kwargs):
        event = {
            "session_id": self.desk.sid,
            "cwd": str(self.desk.root),
            "hook_event_name": kind,
            **kwargs,
        }
        hooks = json.loads((self.plugin / "hooks/hooks.json").read_bytes())["hooks"]
        target = kwargs.get("command_name", kwargs.get("tool_name", kwargs.get("source", "")))
        matches = [
            h
            for group in hooks[kind]
            if re.search(group.get("matcher", ""), target)
            for h in group["hooks"]
            if not h.get("async") and not h.get("asyncRewake")
        ]
        if kind == "PostToolUse" and not matches:
            return {}
        [command] = matches
        assert command["command"] == "node"
        path = command["args"][0].removeprefix(builder.PREFIX)
        proc = subprocess.run(
            [NODE, str(self.plugin / path)],
            cwd=self.desk.root,
            env=self.env,
            timeout=17,
            input=json.dumps(event).encode(),
            capture_output=True,
            check=True,
        )
        assert not proc.stderr
        for v in (
            QUESTION,
            ANSWER,
            SOURCE,
            NOTE,
            self.desk.sid,
            self.config["token"],
            self.tag,
            self.card["name"],
            self.card["mission"],
            self.letter,
        ):
            assert v.encode() not in proc.stdout
        return json.loads(proc.stdout) if proc.stdout else {}

    def command(self, name, arg="", *, prompt=None):
        self.prompt = prompt or str(uuid.uuid4())
        self.event("UserPromptSubmit", prompt_id=self.prompt, prompt=f"/hub:{name} {arg}")
        result = self.event(
            "UserPromptExpansion",
            command_source="plugin",
            expansion_type="slash_command",
            command_name=f"hub:{name}",
            command_args=arg,
            prompt_id=self.prompt,
        )
        if "decision" in result:
            return result["decision"]
        assert set(result) == {"hookSpecificOutput"}
        extra = result["hookSpecificOutput"]
        assert set(extra) == {"hookEventName", "additionalContext"}
        state = json.loads(extra["additionalContext"].removeprefix("HUB_RESULT "))
        assert set(state) == {"status"}
        return state["status"]

    def envelope(self):
        return self.sender.act("view", {"view": "envelope"}, letter=self.letter)


@pytest.fixture
def hook(lab, people, plugin, tmp_path, monkeypatch):
    return Hook(lab, people, plugin, tmp_path, monkeypatch)


@contextmanager
def broker(hook, *, crash_on_reply=False):
    proc = subprocess.Popen(
        [NODE, str(HERE / "isolated_broker.mjs"), str(hook.plugin)],
        cwd=hook.desk.root,
        env={**hook.env, "TEST_ISOLATED_CRASH_ON_REPLY": "1" if crash_on_reply else "0"},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    q = queue.Queue()

    def pump():
        for line in proc.stdout:
            q.put(json.loads(line))

    reader = threading.Thread(target=pump, daemon=True)
    reader.start()

    def send(value):
        proc.stdin.write(json.dumps(value).encode() + b"\n")
        proc.stdin.flush()

    def expect(kind, part=""):
        while True:
            obj = q.get(timeout=12)
            if kind in obj and part in str(obj[kind]):
                return obj.get("data")
            assert "label" in obj, f"Unexpected event type: {list(obj)}"

    try:
        send(hook.receiver.key.hex())
        expect("ready")
        yield send, expect
    finally:
        proc.stdin.close()
        try:
            proc.wait(timeout=4)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=5)
            raise
        reader.join(timeout=3)
        assert proc.returncode == (46 if crash_on_reply else 0) and not proc.stderr.read()


def test_crash_after_commit_requires_manual_reconciliation(hook):
    with broker(hook, crash_on_reply=True) as (send, expect):
        assert hook.command("control", "start " + hook.letter) == "review_terminal"
        expect("ask", "手写")
        send(ANSWER)
        expect("ask", "来源")
        send(SOURCE)
        expect("confirm")
        send(True)

    pending = hook.folder / "isolated-pending" / (hook.tag + ".json")
    record = json.loads(pending.read_bytes())
    assert set(record) == {"op", "at", "letter", "job"}
    assert record["letter"] == hook.letter and record["op"] == "reply"
    result = hook.envelope()
    assert result["state"] == "replied" and result["version"] == 4
    hook.receiver.authorize()
    hook.event("SessionStart", source="resume")
    with broker(hook) as (send, expect):
        assert hook.command("reply", hook.letter) == "block"
        expect("label", "待核实")
        expect("done")
        for acknowledge in (False, True):
            assert hook.command("inbox") == "review_terminal"
            rows = expect("label", "信封")
            assert any(x["id"] == hook.letter and x["state"] == "replied" for x in rows)
            assert expect("confirm", "不会重发") == record
            send(acknowledge)
            expect("done")
            assert pending.exists() is not acknowledge
    assert hook.envelope()["version"] == 4


@pytest.mark.parametrize("missing", [True, False], ids=["no-prompt-id", "broken-turn-file"])
def test_stop_before_notice_even_when_control_cannot_proceed(hook, missing):
    args = {
        "command_source": "plugin",
        "expansion_type": "slash_command",
        "command_name": "hub:control",
    }
    if not missing:
        (hook.home / "turns").write_text("invalid path", encoding="utf8")
        args["prompt_id"] = str(uuid.uuid4())
    event = "UserPromptExpansion"
    for action in ("status", "stop", "resume"):
        assert hook.event(event, command_args=action, **args)["decision"] == "block"
    if not missing:
        (hook.home / "turns").unlink()
    assert hook.command("control", "status") == "stopped"
    assert hook.command("control", "resume") == "idle"
    assert not hook.envelope()["picked_at"]


def test_no_broker_no_actions_and_no_free_text(hook):
    assert hook.command("control", "start " + hook.letter) == "block"
    assert not hook.envelope()["picked_at"]
    for name, arg in [
        ("delegate", NOTE),
        ("reply", hook.letter + " " + ANSWER),
        ("agent", "change"),
        ("confirm", "1111111111"),
        ("connect", "private"),
        ("run", "{}"),
        ("control", "on"),
    ]:
        assert hook.command(name, arg) == "block"
    denial = hook.event("UserPromptSubmit", prompt="/hub:delegate " + NOTE)
    assert denial["decision"] == "block"
    assert denial["hookSpecificOutput"]["suppressOriginalPrompt"]
    assert hook.event("PostToolUse", tool_name="Skill", tool_input={"skill": "hub:run"}) == {}
    assert hook.event("UserPromptSubmit", prompt_id="hello", prompt="ordinary") == {}
    assert hook.event("PreToolUse", prompt_id="hello", tool_name="Read") == {}


def test_one_fetch_manual_edit_release_and_normal_tools(hook):
    with broker(hook) as (send, expect):
        assert hook.command("control", "start " + hook.letter) == "review_terminal"
        assert expect("label", "来信")["question"] == QUESTION
        assert hook.envelope()["picked_at"]
        for tool in ("Skill", "Bash", "Read"):
            result = hook.event(
                "PreToolUse",
                tool_name=tool,
                prompt_id=hook.prompt,
                tool_input={"skill": "hub:run", "args": "{}"},
            )
            assert result["hookSpecificOutput"]["permissionDecision"] == "deny"
            assert result["continue"] is False
        expect("ask", "手写")
        send("first candidate")
        expect("ask", "来源")
        send("old")
        draft = expect("confirm")
        assert draft["revision"] == 1 and draft["peer"] == hook.sender.member
        assert hook.envelope()["state"] == "accepted"
        send("edit")
        expect("ask", "新答复")
        send(ANSWER)
        expect("ask", "新来源")
        send(SOURCE)
        draft = expect("confirm")
        assert draft["body"]["answer"] == ANSWER and draft["revision"] == 2
        send(True)
        expect("label", "已提交")
        expect("done")
        assert hook.envelope()["state"] == "replied"
        item = hook.sender.act(
            "read",
            {"version": 4},
            peer=hook.receiver.member,
            letter=hook.letter,
            agent=hook.card["agent_id"],
            frozen=1,
        )
        assert item["answer"] == ANSWER and item["source"] == SOURCE
        assert hook.event("UserPromptSubmit", prompt_id="normal", prompt="ordinary work") == {}
        for tool in ("Write", "Read", "Bash"):
            assert hook.event("PreToolUse", prompt_id="normal", tool_name=tool) == {}
        for path in hook.home.rglob("*.json"):
            contents = path.read_text(encoding="utf8")
            assert not any(s in contents for s in (QUESTION, ANSWER, SOURCE, "first candidate"))


def test_question_review_and_read_back_in_the_terminal(hook):
    role = hook.sender.act("create", CARD)
    with broker(hook) as (send, expect):
        # No user-supplied content in the developer prompt or hook output.
        assert hook.command("delegate") == "review_terminal"
        expect("ask", "输入序号")
        send("1")
        expect("ask", "标题")
        send("初稿")
        expect("ask", "问题")
        send("DiscardedText")
        preview = expect("confirm")
        assert preview["peer"] == hook.sender.member
        assert preview["agent"] == role["agent_id"]
        send("edit")
        expect("ask", "新标题")
        send("标题")
        expect("ask", "新问题")
        send(QUESTION)
        new = expect("confirm")
        assert new["revision"] == 2 and new["body"]["question"] == QUESTION
        assert new["body"]["client_id"] == preview["body"]["client_id"]
        send(True)
        key = expect("label", "已提交")["id"]
        expect("done")
        bind = dict(
            letter=key,
            agent=role["agent_id"],
            peer=hook.receiver.member,
            frozen=1,
            active=1,
            instance="1" * 32,
            stop="2" * 64,
            job="3" * 32,
        )
        opened = hook.sender.act("start", {"version": 2}, **bind)
        assert opened["question"] == QUESTION
        hook.sender.act("reply", {"version": 3, "draft_version": 0, "answer": ANSWER}, **bind)
        assert hook.command("inbox", key) == "review_terminal"
        assert expect("label", "来信")["answer"] == ANSWER
        expect("done")
        # Reading a reply never creates a second drafting grant.
        blocked = hook.event(
            "PreToolUse",
            prompt_id=hook.prompt,
            tool_name="Skill",
            tool_input={"skill": "hub:run", "args": '{"op":"reply"}'},
        )
        assert blocked["hookSpecificOutput"]["permissionDecision"] == "deny"


def test_no_free_text_preview_for_private_terms_or_local_notes(hook):
    hook.sender.act("create", CARD)
    with broker(hook) as (send, expect):
        assert hook.command("delegate") == "review_terminal"
        expect("ask", "输入序号")
        send("1")
        expect("ask", "标题")
        send("Safe heading")
        expect("ask", "问题")
        send(NOTE)
        expect("rejected")
        expect("done")
        assert hook.command("control", "start " + hook.letter) == "review_terminal"
        expect("ask", "手写")
        send("sk-or-v1-" + "9" * 64)
        expect("ask", "来源")
        send("")
        expect("rejected")
        expect("done")
        assert hook.envelope()["state"] == "accepted"


@pytest.mark.parametrize("change", ["blocked", "deleted", "updated", "invalid-utf8"])
def test_shared_terms_are_explicit_and_revalidated(hook, tmp_path, change):
    folder = tmp_path / "managed"
    folder.mkdir()
    rule = folder / "private-terms.txt"
    rule.write_text(ANSWER if change == "blocked" else "PendingTerm593", encoding="utf8")
    hook.env["TEAM_HUB_SHARED_TERMS_FILE"] = str(rule)
    with broker(hook) as (send, expect):
        assert hook.command("control", "start " + hook.letter) == "review_terminal"
        expect("ask", "手写")
        send(ANSWER)
        expect("ask", "来源")
        send(SOURCE)
        if change != "blocked":
            expect("confirm")
            if change == "deleted":
                rule.unlink()
            elif change == "invalid-utf8":
                rule.write_bytes(b"\xff")
            else:
                rule.write_text(ANSWER, encoding="utf8")
            send(True)
        expect("rejected")
        expect("done")
    assert hook.envelope()["state"] == "accepted"


def test_single_draft_rejects_other_turn_and_raw_approval(hook):
    with broker(hook) as (send, expect):
        assert hook.command("control", "start " + hook.letter) == "review_terminal"
        expect("ask", "手写")
        send(ANSWER)
        expect("ask", "来源")
        send("")
        expect("confirm")
        assert (
            hook.event("PreToolUse", tool_name="Bash")["hookSpecificOutput"]["permissionDecision"]
            == "deny"
        )
        assert hook.command("control", "start " + hook.letter) == "block"
        assert hook.command("confirm", "abcde99999") == "block"
        assert hook.envelope()["state"] == "accepted"
        send(False)
        expect("done")
        assert hook.command("reply", hook.letter) == "review_terminal"
        expect("ask", "手写")
        send("")
        expect("done")
        assert hook.envelope()["state"] == "accepted"


@pytest.mark.parametrize(
    "event",
    [
        "stop",
        "resume",
        "compact",
        "locked-compact",
        "clear",
        "new-policy",
        "lost-rules",
        "withdraw",
    ],
)
def test_discard_stale_confirmations(hook, event):
    with broker(hook) as (send, expect):
        assert hook.command("control", "start " + hook.letter) == "review_terminal"
        expect("ask", "手写")
        send(ANSWER)
        expect("ask", "来源")
        send(SOURCE)
        expect("confirm")
        if event == "stop":
            assert hook.command("control", "stop") == "stopped"
            assert hook.command("control", "resume") == "idle"
        elif event in {"resume", "compact", "locked-compact"}:
            state = hook.folder / "runtime" / (hook.tag + ".json")
            instance = json.loads(state.read_bytes())["instance"]
            if event == "locked-compact":
                lock = state.with_suffix(".json.lock")
                lock.mkdir()
                try:
                    hook.event("SessionStart", source="compact")
                finally:
                    lock.rmdir()
                assert json.loads(state.with_suffix(".end").read_bytes())["instance"] == instance
            else:
                hook.event("SessionStart", source=event)
                assert json.loads(state.read_bytes())["instance"] != instance
        elif event == "clear":
            hook.event("SessionEnd", reason="clear", prompt_id=str(uuid.uuid4()))
        elif event == "new-policy":
            (hook.home / "private-terms.txt").write_text(ANSWER)
        elif event == "lost-rules":
            (hook.plugin / "lib/sensitive.json").unlink()
        else:
            hook.sender.act(
                "cancel",
                {"version": 3},
                peer=hook.receiver.member,
                agent=hook.card["agent_id"],
                letter=hook.letter,
                frozen=1,
            )
        send(True)
        expect("rejected")
        expect("done")
        assert hook.envelope()["state"] == ("cancelled" if event == "withdraw" else "accepted")
