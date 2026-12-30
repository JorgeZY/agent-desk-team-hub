"""Opt-in real Claude Code + ConPTY. All identity and model traffic stays on loopback."""

import json
import os
import re
import subprocess
import tempfile
import threading
import time
import uuid
from contextlib import contextmanager, suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from test_claude_cli import CLI, fake_model  # noqa: F401
from test_guard_cli import setup
from test_interactive_desk import terminal, wait
from test_isolation_client import (
    ANSWER,
    HERE,
    NODE,
    NOTE,
    QUESTION,
    SOURCE,
    Hook,
    broker,
    hook,  # noqa: F401
    plugin,  # noqa: F401
    strict_hub,  # noqa: F401
)
from test_isolation_server import approve_review

pytestmark = pytest.mark.skipif(
    not CLI or not NODE, reason="set a disposable-test TEAM_HUB_CLAUDE_BIN"
)
interactive = pytest.mark.skipif(
    os.name != "nt" or os.getenv("TEAM_HUB_INTERACTIVE") != "1",
    reason="set TEAM_HUB_INTERACTIVE=1 with pywinpty for ConPTY",
)


def invoke(env, desk, prompt, *, package, resume=False, denied=False, read=False):
    assert Path(CLI).is_absolute() and Path(CLI).is_file()
    assert env["ANTHROPIC_BASE_URL"].startswith("http://127.0.0.1:")
    result = subprocess.run(
        [
            CLI,
            "-p",
            prompt,
            "--resume" if resume else "--session-id",
            str(uuid.uuid4()) if denied else desk.sid,
            "--setting-sources",
            "user",
            "--strict-mcp-config",
            "--plugin-dir",
            str(package),
            "--tools",
            "Read" if read else "Skill",
            *(["--allowedTools", "Read"] if read else []),
            "--permission-mode",
            "default",
            "--max-turns",
            "5",
        ],
        env=env,
        cwd=desk.root,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=60,
    )
    if denied:
        assert "独立审核终端" in (result.stdout + result.stderr).decode("utf8", "replace")
    else:
        assert result.returncode == 0


def control_turn(env, desk, package, mode, model):
    """Give the host Read. Only the following ordinary prompt can actually use it."""
    marker, fresh = uuid.uuid4().hex, uuid.uuid4().hex
    file = desk.root / "local-sample.txt"
    file.write_text(marker, encoding="utf8")
    restricted, normal = [], []

    def dispatch(req, server):
        server.tool = ""
        messages = json.dumps(req.get("messages", []))
        if fresh in messages:
            seen = normal
        elif "HUB_RESULT" in messages:
            seen = restricted
        else:
            return
        seen.append(marker in messages)
        if len(seen) == 1:
            server.tool = "Read"
            server.params = {"file_path": str(file)}
            server.use_id = "toolu_" + uuid.uuid4().hex
            server.result = None

    model.dispatch = dispatch
    invoke(env, desk, "/hub:control " + mode, package=package, read=True)
    result = model.desk_result
    assert restricted == [False]
    invoke(env, desk, fresh, package=package, resume=True, read=True)
    assert normal == [False, True]
    return result


@pytest.mark.parametrize("mode", ["status", "stop", "resume"])
def test_pure_control_turn_deferred_read(hook, fake_model, mode):  # noqa: F811
    setup(hook.env, fake_model)
    if mode == "resume":
        assert hook.command("control", "stop") == "stopped"
    result = control_turn(hook.env, hook.desk, hook.plugin, mode, fake_model)
    assert result == {"status": "stopped" if mode == "stop" else "idle"}
    assert hook.envelope()["state"] == "open" and not hook.envelope()["picked_at"]


def test_reject_sensitive_argument_even_without_rules(hook, fake_model):  # noqa: F811
    setup(hook.env, fake_model)
    leaked = []

    def dispatch(req, server):
        server.tool = ""
        if NOTE in json.dumps(req, ensure_ascii=False):
            leaked.append(True)

    fake_model.dispatch = dispatch
    invoke(hook.env, hook.desk, "/hub:delegate " + NOTE, package=hook.plugin, denied=True)
    (hook.plugin / "lib/sensitive.json").unlink()
    invoke(
        hook.env,
        hook.desk,
        "/hub:reply " + hook.letter + " " + NOTE,
        package=hook.plugin,
        denied=True,
    )
    assert not leaked and not hook.envelope()["picked_at"]


def test_read_and_resume_never_return_material(hook, fake_model):  # noqa: F811
    setup(hook.env, fake_model)
    seen = []
    resume = "SyntheticNormalPrompt995"
    markers = (NOTE, QUESTION, "私有分页问题", hook.card["mission"], hook.config["token"])

    def dispatch(req, server):
        server.tool = ""
        raw = json.dumps(req, ensure_ascii=False)
        seen.append((resume in raw, any(marker in raw for marker in markers)))

    fake_model.dispatch = dispatch
    with broker(hook) as (send, expect):
        invoke(hook.env, hook.desk, "/hub:control start " + hook.letter, package=hook.plugin)
        assert hook.envelope()["picked_at"], "A no-op would also hide the text"
        assert expect("label", "来信")["question"] == QUESTION
        expect("ask", "手写")
        send("")
        expect("done")
        invoke(hook.env, hook.desk, resume, resume=True, package=hook.plugin)
    assert any(resumed for resumed, _ in seen) and not any(leak for _, leak in seen)
    transcripts = list(Path(hook.env["CLAUDE_CONFIG_DIR"]).rglob("*.jsonl"))
    assert transcripts
    for file in transcripts:
        for line in file.read_text(encoding="utf8").splitlines():
            text = json.dumps(json.loads(line), ensure_ascii=False)
            assert not any(marker in text for marker in markers)
    assert hook.envelope()["state"] == "accepted"


def test_status_turn_stops_first_tool_then_normal_read_succeeds(hook, fake_model):  # noqa: F811
    setup(hook.env, fake_model)
    file = hook.desk.root / "local-sample.txt"
    marker, ordinary = "SyntheticReadControl115", "SyntheticNormalReadTurn556"
    file.write_text(marker, encoding="utf-8")
    attempts, allowed = [], []

    def dispatch(req, server):
        server.tool = ""
        messages = json.dumps(req.get("messages", []), ensure_ascii=False)
        if ordinary in messages:
            target = allowed
        elif hook.letter in messages:
            target = attempts
        else:
            return
        target.append(marker in messages)
        if len(target) == 1:
            server.tool = "Read"
            server.params = {"file_path": str(file)}
            server.use_id = "toolu_" + uuid.uuid4().hex
            server.result = None

    fake_model.dispatch = dispatch
    with broker(hook) as (send, expect):
        invoke(
            hook.env, hook.desk, "/hub:control start " + hook.letter, package=hook.plugin, read=True
        )
        assert hook.envelope()["picked_at"] and attempts == [False]
        expect("ask", "手写")
        send("")
        expect("done")
        invoke(hook.env, hook.desk, ordinary, resume=True, package=hook.plugin, read=True)
    assert len(allowed) >= 2 and not allowed[0] and any(allowed[1:])


class Gateway(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_POST(self):
        assert self.path == "/synthetic"
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        self.server.requests.append(req)
        self.server.continue_request.wait(8)
        text = {"answer": ANSWER, "source_ids": ["F1"] if self.server.use_fact else []}
        data = json.dumps(
            {
                "choices": [
                    {
                        "finish_reason": "stop",
                        "message": {"role": "assistant", "content": json.dumps(text)},
                    }
                ]
            }
        ).encode()
        with suppress(OSError):
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)


@contextmanager
def gateway():
    with ThreadingHTTPServer(("127.0.0.1", 0), Gateway) as server:
        server.requests = []
        server.continue_request = threading.Event()
        server.use_fact = False
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield server
        finally:
            server.continue_request.set()
            server.shutdown()
            thread.join(timeout=5)


@contextmanager
def reviewer(hook, server=None):  # noqa: F811
    import pyte
    from winpty import PtyProcess

    assert hook.config["url"].startswith("http://127.0.0.1:")
    env = dict(hook.env)
    args = [NODE]
    if server is not None:
        env.update(
            TEAM_HUB_OPENROUTER_MODEL="vendor/test-model",
            OPENROUTER_API_KEY="sk-or-v1-" + "0" * 64,
            TEST_ISOLATED_PORT=str(server.server_port),
        )
        args += ["--import", (HERE / "isolated_gateway.mjs").as_uri()]
    args.append(str(hook.plugin / "bin/review.mjs"))
    proc = PtyProcess.spawn(
        args,
        cwd=str(hook.desk.root),
        env=env,
        dimensions=(65, 140),
    )
    screen = pyte.Screen(140, 65)
    stream = pyte.Stream(screen)

    def render():
        with suppress(EOFError, OSError):
            while data := proc.read(8192):
                stream.feed(data)

    reader = threading.Thread(target=render, daemon=True)
    reader.start()

    def view():
        return "\n".join(screen.display)

    def type_at(pattern, value):
        # Only feed the current prompt, never a label embedded in mail.
        wait(lambda: pattern in screen.display[screen.cursor.y], 10)
        proc.write(value + "\r")

    confirmations = set()

    def confirm():
        def current():
            match = re.search(r"确认请输入 ([0-9a-f]{8})", screen.display[screen.cursor.y])
            return match and match[1] not in confirmations

        wait(current, 10)
        code = re.search(r"确认请输入 ([0-9a-f]{8})", screen.display[screen.cursor.y])[1]
        confirmations.add(code)
        proc.write(code + "\r")
        return code

    def pair_code(count):
        pattern = r'"code": "([A-Z2-9]{8})"'
        wait(lambda: len(re.findall(pattern, view())) == count)
        code = re.findall(pattern, view())[-1]
        if fresh and count == 1:
            hook.bob.post("pair/approve", json={"code": code}).raise_for_status()
        else:
            assert approve_review(hook.bob, code)["approved"]
        type_at("完成后按回车", "")

    try:
        fresh = server is None
        if fresh:
            type_at("尚未配对", hook.config["url"])
            pair_code(1)
        confirm()
        pair_code(2 if fresh else 1)
        wait(lambda: "独立审核终端已就绪" in view())
        assert ("仅手写" if fresh else "vendor/test-model") in view()
        yield type_at, confirm, view
    finally:
        if proc.isalive():
            with suppress(EOFError, OSError):
                proc.write("\x03")
        reader.join(timeout=3)
        if proc.isalive():
            with suppress(ProcessLookupError, OSError):
                proc.terminate(force=True)
        reader.join(timeout=2)


@interactive
def test_fresh_pair_and_role_without_model_or_personal_config(hook, tmp_path):  # noqa: F811
    fresh = tmp_path / "new-isolated-profile"
    hook.env["TEAM_HUB_ISOLATED_HOME"] = str(fresh)
    personal = Path(hook.env["TEAM_HUB_HOME"])
    assert not personal.exists()
    old = (hook.home / "connection.json").read_bytes()
    with reviewer(hook) as (type_at, confirm, view):
        assert hook.command("agent") == "review_terminal"
        type_at("新建输入", "create")
        type_at("公开角色名", "FreshTester")
        type_at("公开项目简称", "Sample")
        type_at("公开职责", "Explain the test")
        type_at("专长", "Sample")
        confirm()
        wait(lambda: "已提交" in view())
        assert "FreshTester" in str(hook.sender.act("view", {"view": "directory"}))
    assert (fresh / "plugin/connection.json").exists() and not personal.exists()
    assert (hook.home / "connection.json").read_bytes() == old


@interactive
@pytest.mark.parametrize("revoked", [False, True])
def test_terminal_authorized_excerpt_request_and_send(hook, revoked):  # noqa: F811
    with gateway() as server, reviewer(hook, server) as (type_at, confirm, view):
        server.use_fact = True
        server.continue_request.set()
        assert hook.command("knowledge") == "review_terminal"
        type_at("授权摘录", "add")
        type_at("输入序号", "1")
        type_at("对方成员", hook.sender.member)
        type_at("来源名", SOURCE)
        type_at("项目摘录", "SelectedExcerpt785")
        type_at("有效天数", "1")
        confirm()
        wait(lambda: "已保存授权摘录" in view())
        assert hook.command("control", "start " + hook.letter) == "review_terminal"
        type_at("摘录序号", "1")
        type_at("OpenRouter 起草", "ai")
        assert not server.requests
        confirm()
        wait(lambda: ANSWER in view())
        assert hook.envelope()["state"] == "accepted"
        assert len(server.requests) == 1
        data = server.requests[0]["messages"]
        assert json.loads(data[1]["content"]) == {
            "question": QUESTION,
            "topic": "私有分页问题",
            "role": hook.card["name"],
            "mission": hook.card["mission"],
            "facts": [{"id": "F1", "text": "SelectedExcerpt785"}],
        }
        assert not any(
            s in json.dumps(data)
            for s in (
                hook.desk.sid,
                NOTE,
                hook.desk.root.name,
                hook.config["token"],
                hook.sender.member,
                SOURCE,
            )
        )
        if revoked:
            facts = hook.folder / "isolated-facts" / (hook.tag + ".json")
            assert len(json.loads(facts.read_bytes())) == 1
            facts.write_text("[]", encoding="utf8")
            confirm()
            wait(lambda: "本次操作已停止" in view())
            assert hook.envelope()["state"] == "accepted"
            return
        confirm()
        wait(lambda: hook.envelope()["state"] == "replied")
        sent = hook.sender.act(
            "read",
            {"version": 4},
            peer=hook.receiver.member,
            letter=hook.letter,
            agent=hook.card["agent_id"],
            frozen=1,
        )
        assert sent["answer"] == ANSWER and sent["source"] == SOURCE


@interactive
def test_terminal_cancels_late_completion(hook):  # noqa: F811
    with gateway() as server, reviewer(hook, server) as (type_at, confirm, view):
        assert hook.command("control", "start " + hook.letter) == "review_terminal"
        type_at("OpenRouter 起草", "ai")
        confirm()
        wait(lambda: len(server.requests) == 1)
        assert hook.command("control", "stop") == "stopped"
        wait(lambda: "本次操作已停止" in view(), 4)
        assert hook.command("control", "resume") == "idle"
        server.continue_request.set()
        time.sleep(0.4)
        assert ANSWER not in view() and "核对最终内容" not in view()
        assert hook.envelope()["state"] == "accepted" and len(server.requests) == 1


@interactive
def test_compact_revokes_pending_terminal_confirmation(
    lab,
    people,
    fake_model,  # noqa: F811
    plugin,  # noqa: F811
    monkeypatch,
):
    def instance():
        return json.loads((ctx.folder / "runtime" / (ctx.tag + ".json")).read_bytes())["instance"]

    with tempfile.TemporaryDirectory(prefix="desk-wake-", ignore_cleanup_errors=True) as tmp:
        ctx = Hook(lab, people, plugin, Path(tmp), monkeypatch)
        setup(ctx.env, fake_model)
        config = Path(ctx.env["CLAUDE_CONFIG_DIR"])
        ordinary = "SyntheticOrdinaryAfterPreview887"
        seen = []

        def dispatch(req, server):
            server.tool = ""
            if ordinary in json.dumps(req.get("messages", [])):
                seen.append(True)

        def enter(proc, value):
            proc.write(value)
            time.sleep(0.35)
            proc.write("\r")

        def compacted():
            return any(
                '"compact_boundary"' in p.read_text(encoding="utf8")
                for p in config.rglob("*.jsonl")
            )

        fake_model.dispatch = dispatch
        command = "/hub:control start " + ctx.letter
        with (
            gateway() as server,
            reviewer(ctx, server) as (type_at, confirm, view),
            terminal(ctx.desk, ctx.env, ctx.plugin, command=command) as proc,
        ):
            type_at("OpenRouter 起草", "")
            type_at("手写答复", ANSWER)
            type_at("来源", SOURCE)
            wait(lambda: "核对最终内容" in view() and "确认请输入" in view() and ANSWER in view())
            assert not server.requests
            assert ctx.envelope()["state"] == "accepted"
            wait(lambda: getattr(fake_model, "desk_result", None))
            assert fake_model.desk_result == {"status": "review_terminal"}
            before = instance()
            enter(proc, ordinary)
            wait(lambda: seen)
            assert instance() == before
            enter(proc, "/compact")
            wait(compacted)
            wait(lambda: instance() != before)
            assert proc.isalive()
            assert ctx.envelope()["state"] == "accepted"
            if "本次操作已停止" not in view():
                # Only a disposable registered user on the loopback Hub. No live gateway.
                confirm()
            wait(lambda: "本次操作已停止" in view() or "已提交" in view())
            assert not server.requests
            assert "已提交" not in view()
            assert ctx.envelope()["state"] == "accepted"


@interactive
def test_two_terminals_send_edit_compact_and_resume(
    lab,
    people,
    fake_model,  # noqa: F811
    plugin,  # noqa: F811
    monkeypatch,
):
    """A full interactive conversation on both sides of the local IPC boundary."""
    with tempfile.TemporaryDirectory(prefix="desk-wake-", ignore_cleanup_errors=True) as tmp:
        ctx = Hook(lab, people, plugin, Path(tmp), monkeypatch)
        setup(ctx.env, fake_model)
        config = Path(ctx.env["CLAUDE_CONFIG_DIR"])
        ordinary, resumed = "DevelopmentTurn872", "FreshResumeMarker765"
        edited = "ApprovedFinalAnswer413"
        markers = [QUESTION, NOTE, ANSWER, edited, SOURCE, ctx.card["mission"], ctx.config["token"]]
        seen = []

        def dispatch(req, server):
            server.tool = ""
            data = json.dumps(req, ensure_ascii=False)
            seen.append((ordinary in data, resumed in data, any(s in data for s in markers)))

        def compacted():
            return any(
                '"compact_boundary"' in p.read_text(encoding="utf8")
                for p in config.rglob("*.jsonl")
            )

        def enter(proc, value):
            proc.write(value)
            time.sleep(0.35)
            proc.write("\r")

        fake_model.dispatch = dispatch
        command = "/hub:control start " + ctx.letter
        with gateway() as server, reviewer(ctx, server) as (type_at, confirm, view):
            server.continue_request.set()
            with terminal(ctx.desk, ctx.env, plugin, command=command) as proc:
                wait(lambda: "OpenRouter 起草" in view())
                assert ctx.envelope()["picked_at"] and not server.requests
                type_at("OpenRouter 起草", "ai")
                markers.append(confirm())
                wait(lambda: ANSWER in view())
                type_at("确认请输入", "edit")
                type_at("新答复", edited)
                type_at("新来源", SOURCE)
                markers.append(confirm())
                wait(lambda: ctx.envelope()["state"] == "replied")
                assert len(server.requests) == 1
                wait(lambda: getattr(fake_model, "desk_result", None))
                assert fake_model.desk_result == {"status": "review_terminal"}
                enter(proc, ordinary)
                wait(lambda: any(x[0] for x in seen))
                enter(proc, "/compact")
                wait(compacted)
            invoke(ctx.env, ctx.desk, resumed, resume=True, package=plugin)
        assert any(x[1] for x in seen) and not any(x[2] for x in seen)
        for path in config.rglob("*.jsonl"):
            for line in path.read_text(encoding="utf8").splitlines():
                assert not any(
                    s in json.dumps(json.loads(line), ensure_ascii=False) for s in markers
                )
        received = ctx.sender.act(
            "read",
            {"version": 4},
            peer=ctx.receiver.member,
            letter=ctx.letter,
            agent=ctx.card["agent_id"],
            frozen=1,
        )
        assert received["answer"] == edited and received["source"] == SOURCE
