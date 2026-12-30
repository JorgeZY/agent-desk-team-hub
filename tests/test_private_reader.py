"""Original plugin, synthetic identities, real Windows terminal, no online requests."""

import json
import os
import subprocess
import threading
from contextlib import contextmanager, suppress
from pathlib import Path

import pytest
from test_agents import CARD
from test_claude_cli import fake_model  # noqa: F401
from test_interactive_desk import profile, wait
from test_native_plugin import HOOK, NODE, Desk
from test_runtime_cli import NOTE, QUESTION, context, invoke  # noqa: F401

pytestmark = pytest.mark.skipif(not NODE, reason="Node.js required")
interactive = pytest.mark.skipif(
    os.name != "nt" or os.getenv("TEAM_HUB_INTERACTIVE") != "1",
    reason="real ConPTY viewer requires TEAM_HUB_INTERACTIVE=1 and pywinpty",
)


@contextmanager
def reading(desk, env, key):
    from winpty import PtyProcess

    proc = PtyProcess.spawn(
        [NODE, str(HOOK.with_name("view.mjs")), key],
        cwd=str(desk.root),
        env=env,
        dimensions=(52, 160),
    )
    output = []

    def render():
        with suppress(EOFError, OSError):
            while data := proc.read(8192):
                output.append(data)

    reader = threading.Thread(target=render, daemon=True)
    reader.start()

    def view():
        return "".join(output)

    try:
        wait(lambda: "本机阅读器已就绪" in view(), 10)
        yield view
    finally:
        if proc.isalive():
            with suppress(EOFError, OSError):
                proc.terminate(force=True)
        reader.join(timeout=4)


def test_viewer_requires_separate_human_terminal(tmp_path):
    desk = Desk(tmp_path, "terminal")
    result = subprocess.run(
        [NODE, str(HOOK.with_name("view.mjs")), "a" * 32],
        capture_output=True,
        stdin=subprocess.DEVNULL,
        env=profile(tmp_path / "user", desk),
        timeout=5,
    )
    assert result.returncode and not result.stdout
    assert "独立终端" in result.stderr.decode()


@interactive
@pytest.mark.skipif(not os.getenv("TEAM_HUB_CLAUDE_BIN"), reason="set TEAM_HUB_CLAUDE_BIN")
@pytest.mark.parametrize("policy", ["default", "shared_question", "private_note"])
def test_private_reader_after_first_pickup(context, policy):  # noqa: F811
    _, desk, _, sender, key, env, model = context
    if policy != "default":
        env["TEAM_HUB_ALLOW_MODEL_CONTEXT"] = "1"
        if policy == "shared_question":
            shared = desk.home / "private-terms.txt"
            shared.write_text(QUESTION, encoding="utf8")
            env["TEAM_HUB_SHARED_TERMS_FILE"] = str(shared)
        else:
            (desk.home / "plugin/private-terms.txt").write_text(NOTE, encoding="utf8")
    seen = []

    def dispatch(req, server):
        server.tool = ""
        seen.append(json.dumps(req, ensure_ascii=False))

    model.dispatch = dispatch
    invoke(env, desk, "/hub:control start " + key)
    assert sender.get("letters/" + key).raise_for_status().json()["picked_at"]
    assert model.desk_result["local_read"] and not model.desk_result["displayed"]
    if policy != "default":
        assert "已改为仅本机阅读" in model.desk_result["next"]
    with reading(desk, env, key) as view:
        invoke(env, desk, "/hub:inbox " + key, resume=True)
        assert model.desk_result["displayed"]
        wait(lambda: QUESTION in view(), 5)
        assert NOTE not in view()
    assert seen and all(QUESTION not in data and NOTE not in data for data in seen)
    transcripts = list(Path(env["CLAUDE_CONFIG_DIR"]).rglob("*.jsonl"))
    assert transcripts
    for path in transcripts:
        text = path.read_text(encoding="utf8")
        assert QUESTION not in text and NOTE not in text
    assert not list((desk.home / "plugin/readers").glob("*.json"))


@interactive
def test_viewer_outgoing_reply_is_one_shot(tmp_path, lab, people, monkeypatch):
    monkeypatch.delenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", raising=False)
    _, a, b = people
    sender, receiver = Desk(tmp_path, "sender"), Desk(tmp_path, "receiver")
    sender.pair(lab, a)
    receiver.pair(lab, b)
    role = receiver.confirm(receiver.run("create", **CARD, instructions=NOTE))["role"]
    sent = sender.confirm(
        sender.run(
            "delegate",
            agent_id=role["agent_id"],
            agent_version=1,
            question=QUESTION,
            topic="Read test",
        )
    )
    key = sent["letter"]["id"]
    assert receiver.command("control", "start " + key)["local_read"]
    answer, source = "ApprovedReply386", "PublicOption731"
    draft = receiver.run("reply", letter_id=key, version=3, answer=answer, source=source)
    assert receiver.confirm(draft)["state"] == "replied"
    env = profile(tmp_path / "profile", sender)
    with reading(sender, env, key) as view:
        result = sender.command("inbox", key)
        assert result["displayed"] and "answer" not in result["letter"]
        wait(lambda: answer in view() and source in view(), 5)
        assert all(s not in repr(result) + sender.system_message for s in (answer, source))
    assert not sender.command("inbox", key)["displayed"]
