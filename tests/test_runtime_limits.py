"""Run the shipped safety hooks against an isolated loopback Hub and synthetic identities."""

import json
import os
import shutil
import subprocess
import threading
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from fastapi import HTTPException
from test_agents import CARD, register, session
from test_desk_control import listener
from test_guardrails import after, before, denied, run_hook, skill, submit
from test_handoff import await_button, click
from test_native_plugin import HOOK, NODE, Desk
from test_plugin import pair
from test_watch import send

from hub import letters

pytestmark = pytest.mark.skipif(not NODE, reason="Node.js required")


@pytest.fixture
def inbox(tmp_path, lab, people, monkeypatch):
    monkeypatch.setenv("AGENT_DESK_SESSION", "off")
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    _, alice, bob = people
    desk = Desk(tmp_path, "recipient")
    desk.pair(lab, bob)
    role = desk.confirm(desk.run("create", instructions="PRIVATE_ROLE", **CARD))["role"]
    sender = session(lab, pair(lab, alice)["token"], "a" * 64)
    key = send(sender, role)
    return desk, sender, role, key


def safety(desk, *args, script=HOOK.with_name("safety.mjs"), success=True):
    result = subprocess.run(
        [NODE, str(script), *args],
        cwd=desk.home.parent,
        env={**os.environ, "TEAM_HUB_HOME": str(desk.home)},
        capture_output=True,
        timeout=7,
    )
    assert (result.returncode == 0) == success, result.stderr.decode()
    text = (result.stdout + result.stderr).decode()
    assert not any(
        v in text for v in [desk.sid, str(desk.root), "PRIVATE_ROLE", "plug_", "screen_"]
    )
    return text


def runtime_file(desk):
    (record,) = desk.home.glob("plugin/*/runtime/*.json")
    return record


@pytest.fixture
def drafting(monkeypatch):
    """These scenarios deliberately exercise automatic drafting after pickup."""
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")


def start(desk, key):
    prompt = str(uuid.uuid4())
    submit(desk, prompt, "/hub:control start " + key)
    result = desk.command("control", "start " + key, prompt_id=prompt)
    assert result["start"] and result["letter"]["picked_at"]
    return prompt


def answer(key):
    return skill("reply", letter_id=key, version=3, answer="Candidate answer")


def test_local_pickup_completes_without_blind_draft_or_failed_listener(inbox, monkeypatch):
    monkeypatch.delenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", raising=False)
    desk, sender, _, key = inbox
    assert desk.command("control", "on")["web"]
    prompt = start(desk, key)
    denied(before(desk, prompt, "Skill", answer(key)))
    assert "error" in after(desk, prompt, answer(key))
    assert not list(desk.home.glob("plugin/*/drafts/*/*.json"))
    with listener(desk, {}, "Stop", prompt_id=prompt):
        status = desk.command("control", "status")
        assert status["web"] and not status["active"]
    assert sender.post(f"letters/{key}/read").json()["answer"] is None
    assert desk.run("reply", letter_id=key, version=3, answer="Manual")["local_preview"]


@pytest.mark.parametrize("latest_first", [True, False])
def test_every_pending_reply_holds_the_next_assignment(inbox, latest_first):
    desk, sender, role, first = inbox
    second, third = send(sender, role), send(sender, role)
    drafts = []
    for key in (first, second):
        assert desk.confirm(desk.run("accept", letter_id=key, version=2))["state"] == "accepted"
        assert desk.run("read", letter_id=key)["local_read"]
        drafts.append(desk.run("reply", letter_id=key, version=3, answer="manual"))
    assert desk.command("control", "status")["awaiting_review"]
    if latest_first:
        drafts.reverse()
    assert desk.confirm(drafts[0])["state"] == "replied"
    assert desk.command("control", "status")["awaiting_review"]
    assert "error" in desk.command("control", "start " + third)
    assert sender.get("letters/" + third).json()["state"] == "open"
    assert desk.command("discard", drafts[1]["discard"].split()[-1])["discarded"]
    assert not desk.command("control", "status")["awaiting_review"]
    assert desk.command("control", "start " + third)["local_read"]


@pytest.mark.usefixtures("drafting")
def test_stop_scopes_survive_restart_clear_and_reconnection(inbox, lab, people):
    desk, sender, role, key = inbox
    other = str(uuid.uuid4())
    assert desk.command("watch", "on")["registered"]
    route = desk.command("control", "on")["route"]
    first = start(desk, key)
    preview = after(desk, first, answer(key))
    assert preview["local_preview"]
    second = desk.command("control", "on", session_id=other)
    assert second["web"] and second["route"] != route
    listing = safety(desk, "list")
    assert route in listing and second["route"] in listing
    safety(desk, "stop", route)
    run_hook(desk, "start", "SessionStart", source="resume")
    status = desk.command("control", "status")
    assert status["stopped"] and status["stop_scope"] == "route" and not status["web"]
    assert "error" in desk.command("watch", "on")
    assert "error" in desk.command("control", "on")
    assert "error" in desk.command("inbox", key)
    assert "error" in desk.confirm(preview)
    assert desk.command("control", "status", session_id=other)["web"]
    assert sender.post(f"letters/{key}/read").json()["answer"] is None

    safety(desk, "stop", "--all")
    assert desk.command("control", "resume")["stop_scope"] == "all"
    assert desk.command("control", "status", session_id=other)["stopped"]
    run_hook(desk, "session", "SessionEnd", reason="clear")
    fresh = str(uuid.uuid4())
    assert "error" in desk.command("agent", session_id=fresh)
    safety(desk, "resume", "--all")
    assert not desk.command("control")["web"]
    assert not desk.command("watch")["enabled"]
    assert not desk.command("control", session_id=other)["enabled"]
    assert "error" in desk.confirm(preview)
    assert "error" in after(desk, first, answer(key))
    assert desk.command("inbox", "进度 " + key)["state"] == "accepted"

    assert desk.command("control", "stop")["stopped"]
    assert desk.command("disconnect")["revoked"]
    desk.pair(lab, people[2])
    assert desk.command("control")["stopped"]
    assert not desk.command("control", "resume")["enabled"]
    assert desk.command("agent")["roles"][0]["agent_id"] == role["agent_id"]


def test_independent_emergency_stop_with_busy_lock_and_missing_scanner(inbox, tmp_path):
    desk, _, _, key = inbox
    route = desk.command("control", "on")["route"]
    copy = tmp_path / "damaged"
    shutil.copytree(
        HOOK.parents[1], copy, ignore=shutil.ignore_patterns("sensitive.json", "work.mjs")
    )
    script = copy / "bin" / "safety.mjs"
    record = runtime_file(desk)
    lock = Path(str(record) + ".lock")
    lock.mkdir()
    try:
        safety(desk, "stop", "0000", script=script, success=False)
        assert "本机已停" in safety(desk, "stop", route, script=script)
        assert "已停止" in safety(desk, "list", script=script)
    finally:
        lock.rmdir()
    assert "error" in desk.command("control", "start " + key)
    assert not desk.command("control", "resume")["web"]
    # A failed marker write must not report a successful stop.
    marker = record.with_suffix(".stop")
    marker.unlink()
    marker.mkdir()
    msg = safety(desk, "stop", route, success=False)
    assert "本机已停" not in msg
    assert "error" in desk.command("inbox")


def test_clear_retires_queued_click_and_stale_prompt(inbox, people):
    desk, sender, _, key = inbox
    assert desk.command("control", "on")["web"]
    with listener(desk, {}, "SessionStart") as original:
        button = await_button(people[2], key)
        prompt = str(uuid.uuid4())
        submit(desk, prompt, "Private work")
        click(people[2], key, button).raise_for_status()
        run_hook(desk, "session", "SessionEnd", reason="clear")
        assert original.wait(timeout=6) == 0
        assert not original.stderr.read()
    run_hook(desk, "start", "SessionStart", source="resume")
    with listener(desk, {}, "Stop", prompt_id=prompt) as old:
        assert old.wait(timeout=4) == 0
    assert not desk.command("control")["web"]
    assert desk.command("control", "on")["web"]
    with listener(desk, {}) as fresh:
        new = await_button(people[2], key)
        assert new["offer"] != button["offer"] and not new["queued_until"]
        assert click(people[2], key, button).status_code == 409
        assert desk.command("control", "stop")["stopped"]
        assert fresh.wait(timeout=6) == 0 and not fresh.stderr.read()
    assert sender.get(f"letters/{key}").json()["state"] == "open"


@pytest.mark.parametrize("stage", ["read", "preview", "send"])
@pytest.mark.usefixtures("drafting")
def test_stop_during_network_round_trip(inbox, monkeypatch, stage):
    desk, sender, _, key = inbox
    route = desk.command("control")["route"]
    if stage == "read":

        def operation():
            return desk.command("control", "start " + key)

        function = "read_by_session"
    else:
        prompt = start(desk, key)
        if stage == "preview":

            def operation():
                return after(desk, prompt, answer(key))

            function = "summary"
        else:
            draft = after(desk, prompt, answer(key))

            def operation():
                return desk.confirm(draft)

            function = "save_answer"

    reached = threading.Event()
    resume = threading.Event()
    original = getattr(letters, function)

    def delayed(*args, **kwargs):
        result = original(*args, **kwargs)
        reached.set()
        assert resume.wait(timeout=6)
        return result

    monkeypatch.setattr(letters, function, delayed)
    with ThreadPoolExecutor(max_workers=1) as pool:
        job = pool.submit(operation)
        try:
            assert reached.wait(timeout=6)
            safety(desk, "stop", route)
            if stage == "send":
                assert desk.command("control", "status")["pending"][0]["letter"] == key
            # An immediate resume must not allow a late callback to regain authority.
            safety(desk, "resume", route)
        finally:
            resume.set()
        result = job.result(timeout=8)
    assert "error" in result and not any(
        k in result for k in ("letter", "local_preview", "committed")
    )
    assert not list(desk.home.glob("plugin/*/drafts/*/*.json"))
    current = sender.post(f"letters/{key}/read").raise_for_status().json()
    if stage == "send":
        assert current["state"] == "replied"  # already in flight when stopped
        assert "error" in desk.confirm(draft)
    else:
        assert current["picked_at"] and current["answer"] is None


@pytest.mark.usefixtures("drafting")
def test_ambiguous_publish_cannot_be_retried(inbox, monkeypatch):
    desk, sender, _, key = inbox
    prompt = start(desk, key)
    preview = after(desk, prompt, answer(key))
    attempts = 0

    def unknown(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        raise HTTPException(503, "upstream status unknown")

    monkeypatch.setattr(letters, "save_answer", unknown)
    assert "待核实" in desk.confirm(preview)["error"]
    assert "error" in desk.confirm(preview)
    status = desk.command("control")
    assert status["pending"][0]["letter"] == key
    assert "Candidate answer" not in str(status)
    again = desk.run("reply", letter_id=key, version=3, answer="Candidate answer")
    assert "error" in desk.confirm(again)
    assert attempts == 1 and sender.post(f"letters/{key}/read").json()["answer"] is None


@pytest.mark.usefixtures("drafting")
def test_denials_are_deduplicated_and_failed_work_disarms_listener(inbox):
    desk, _, _, key = inbox
    assert desk.command("control", "on")["web"]
    prompt = start(desk, key)
    for tool_id in ("first", "first", "second"):
        denied(before(desk, prompt, "Bash", tool_use_id=tool_id))
    assert not before(desk, prompt, "Skill", answer(key))
    denied(before(desk, prompt, "Bash", tool_use_id="third"))
    denied(before(desk, prompt, "Skill", answer(key)))
    assert "error" in after(desk, prompt, answer(key))
    assert "error" in after(desk, None, answer(key))
    fresh = str(uuid.uuid4())
    submit(desk, fresh, "Normal prompt")
    assert not before(desk, fresh, "Bash")
    denied(before(desk, prompt, "Bash"))
    assert not desk.command("control")["web"]
    assert not list(desk.home.glob("plugin/*/drafts/*/*.json"))


@pytest.mark.usefixtures("drafting")
def test_incomplete_turn_expiry_stale_stop_and_stop_failure(inbox):
    desk, _, _, key = inbox
    assert desk.command("control", "on")["enabled"]
    prompt = start(desk, key)
    record = runtime_file(desk)
    state = json.loads(record.read_bytes())
    assert state["job"]["until"] - state["job"]["since"] == 90
    state["job"]["until"] = int(time.time()) - 1
    record.write_text(json.dumps(state))
    assert "error" in after(desk, prompt, answer(key))
    denied(before(desk, prompt, "Bash"))
    for stale in (None, str(uuid.uuid4())):
        with listener(desk, {}, prompt_id=stale) as old:
            assert old.wait(timeout=4) == 0
        assert json.loads(record.read_bytes())["busy"]
    run_hook(desk, "session", "StopFailure", prompt_id=prompt)
    assert json.loads(record.read_bytes())["ended"]
    assert "error" in after(desk, prompt, answer(key))
    with listener(desk, {}, prompt_id=prompt) as old:
        assert old.wait(timeout=4) == 0
    run_hook(desk, "start", "SessionStart", source="resume")
    assert not desk.command("control")["web"]
    assert "error" in after(desk, prompt, answer(key))


@pytest.mark.parametrize("reason", ["timeout", "incomplete"])
@pytest.mark.usefixtures("drafting")
def test_next_ordinary_input_does_not_restore_a_failed_listener(inbox, reason):
    desk, _, _, key = inbox
    assert desk.command("control", "on")["web"]
    prompt = start(desk, key)
    record = runtime_file(desk)
    if reason == "timeout":
        state = json.loads(record.read_bytes())
        state["job"]["until"] = int(time.time()) - 1
        record.write_text(json.dumps(state))
    else:
        with listener(desk, {}, "Stop", prompt_id=prompt) as wake:
            assert wake.wait(timeout=4) == 0
    new = str(uuid.uuid4())
    submit(desk, new, "Ordinary development")
    assert not before(desk, new, "Write")
    assert not desk.command("control", "status")["web"]
    assert "error" in after(desk, prompt, answer(key))
    assert desk.command("control", "on")["web"]


def test_idle_and_legacy_control_cannot_reactivate_without_owner(inbox):
    desk, _, _, _ = inbox
    assert desk.command("control", "on")["web"]
    record = runtime_file(desk)
    state = json.loads(record.read_bytes())
    state["seen"] -= 1801
    record.write_text(json.dumps(state))
    with listener(desk, {}, "SessionStart") as expired:
        assert expired.wait(timeout=4) == 0
    assert not desk.command("control")["web"]
    (path,) = desk.home.glob("plugin/*/control/*.json")
    path.write_text(json.dumps({"web": True, "connection": state["connection"]}))
    assert not desk.command("control")["web"]
    assert desk.command("control", "on")["web"]
    run_hook(desk, "start", "SessionStart", source="reload")
    assert not desk.command("control")["web"]


@pytest.mark.usefixtures("drafting")
def test_pause_invalidates_draft_and_cannot_reuse_private_notes(inbox):
    desk, sender, role, key = inbox
    turn = start(desk, key)
    draft = after(desk, turn, answer(key))
    data = {"agent_id": role["agent_id"], "version": 1, "paused": True}
    assert desk.confirm(desk.run("update", **data))["role"]["paused"]
    assert "error" in desk.confirm(draft)
    assert "error" in desk.run("reply", letter_id=key, version=3, answer="No")
    assert not desk.command("inbox", key)["local_instructions"]
    assert sender.post(f"letters/{key}/read").json()["answer"] is None
    assert desk.confirm(desk.run("update", **{**data, "paused": False, "version": 2}))["role"]
    result = desk.command("inbox", key)
    assert result["letter"]["agent_version"] == 1 and not result["local_instructions"]


def test_role_legacy_or_damaged_notes_are_not_rebound_to_a_question(inbox):
    desk, _, _, key = inbox
    (path,) = desk.home.glob("plugin/*/roles/*.json")
    original = json.loads(path.read_bytes())
    path.write_text(json.dumps({"tag": original["tag"], "notes": "Legacy note"}))
    result = desk.command("control", "start " + key)
    assert result.get("start") and result["local_instructions"] == ""
    path.write_text(json.dumps({**original, "notes": "Replaced on disk"}))
    assert not desk.command("inbox", key)["local_instructions"]


def test_question_edit_replaces_only_that_revision(tmp_path, lab, people):
    _, alice, bob = people
    desk = Desk(tmp_path, "author")
    desk.pair(lab, alice)
    dst = session(lab, pair(lab, bob)["token"], "d" * 64)
    role = register(dst)
    data = {"agent_id": role["agent_id"], "agent_version": 1, "topic": "Demo"}
    old = desk.run("delegate", **data, question="First draft")
    independent = desk.run("delegate", **data, question="Another question")
    assert old["revision"] == independent["revision"] == 1
    turn = str(uuid.uuid4())
    code = old["confirm"].split()[1]
    assert desk.command("delegate", "改稿 " + code + " 更新描述", prompt_id=turn)["ready"]
    request = skill("delegate", **data, question="Edited question")
    assert "error" in after(
        desk, turn, skill("delegate", **{**data, "agent_id": "a" * 32}, question="Other")
    )
    revised = after(desk, turn, request)
    assert revised["revision"] == 2 and revised["confirm"] != old["confirm"]
    denied(before(desk, turn, "Skill", request))
    assert "error" in desk.confirm(old)
    assert "error" in desk.command("delegate", "改稿 " + code)
    assert desk.confirm(revised)["committed"] == "delegate"
    assert desk.confirm(independent)["committed"] == "delegate"
    assert "error" in desk.confirm(revised)
    items = dst.get("plugin/inbox").json()["items"]
    assert len(items) == 2
    assert {item["id"] for item in items} == {
        row["id"] for row in desk.command("inbox", "进度")["items"]
    }
    for record in desk.home.glob("plugin/turns/*/*.json"):
        assert not any(v in record.read_text() for v in [code, "First draft", "Edited question"])


@pytest.mark.usefixtures("drafting")
def test_reply_edit_newest_only_and_draft_integrity(inbox):
    desk, sender, _, key = inbox
    first = after(desk, start(desk, key), answer(key))
    second = desk.run("reply", letter_id=key, version=3, answer="Revised answer")
    assert second["revision"] == 2 and "error" in desk.confirm(first)
    code = second["confirm"].split()[1]
    (path,) = desk.home.glob(f"plugin/*/drafts/*/{code}.json")
    draft = json.loads(path.read_bytes())
    draft["plan"]["body"]["answer"] = "Changed after approval"
    path.write_text(json.dumps(draft))
    assert "error" in desk.confirm(second)
    assert sender.post(f"letters/{key}/read").json()["answer"] is None


def test_new_active_session_rejects_unscoped_or_wrong_view_queries(inbox):
    desk, _, _, key = inbox
    prompt = str(uuid.uuid4())
    submit(desk, prompt, "Ordinary work")
    for op in ("find", "mine", "read", "inbox", "reply", "delegate", "accept"):
        denied(before(desk, prompt, "Skill", skill(op)))
        assert "error" in after(desk, prompt, skill(op))
    assert not before(desk, prompt, "Write")
    turn = str(uuid.uuid4())
    assert desk.command("inbox", "进度", prompt_id=turn)["items"]
    assert not before(desk, turn, "Skill", skill("inbox", view="progress", offset=25))
    for params in (skill("inbox"), skill("status", letter_id=key), skill("read", letter_id=key)):
        denied(before(desk, turn, "Skill", params))
        assert "error" in after(desk, turn, params)
    turn = str(uuid.uuid4())
    assert "agents" in desk.command("find", "public", prompt_id=turn)
    denied(before(desk, turn, "Skill", skill("find", query="other")))
    denied(before(desk, turn, "Skill", skill("mine")))
    assert not before(desk, turn, "Skill", skill("find", query="public", offset=20))


def test_protected_input_fails_closed_without_breaking_ordinary_prompt(inbox, tmp_path):
    desk, _, _, _ = inbox
    partial = tmp_path / "partial"
    shutil.copytree(HOOK.parents[1], partial)
    rule = partial / "lib" / "sensitive.json"
    marker = "SENSITIVE_SENTINEL"

    def invoke(**fields):
        data = {
            "cwd": str(desk.root),
            "session_id": desk.sid,
            "prompt_id": str(uuid.uuid4()),
            "hook_event_name": "UserPromptSubmit",
            **fields,
        }
        proc = subprocess.run(
            [NODE, str(partial / "bin" / "entry.mjs")],
            input=json.dumps(data).encode(),
            env={
                **os.environ,
                "TEAM_HUB_HOME": str(desk.home),
                "CLAUDE_PROJECT_DIR": str(desk.root),
            },
            cwd=desk.root,
            check=True,
            capture_output=True,
            timeout=6,
        )
        assert marker.encode() not in proc.stdout + proc.stderr
        return json.loads(proc.stdout) if proc.stdout else None

    def command(name, arg):
        return invoke(
            hook_event_name="UserPromptExpansion",
            command_name="hub:" + name,
            command_args=arg,
            command_source="plugin",
            expansion_type="slash_command",
        )

    for verb in ("reply", "delegate"):
        denied = invoke(prompt=f"/hub:{verb} " + marker * 70000)
        assert denied["decision"] == "block"
        assert denied["hookSpecificOutput"]["suppressOriginalPrompt"]
        assert command(verb, marker * 70000)["decision"] == "block"
    for broken in ("[]", "{}", "{", '[["category", "["]]', '[["partial", "valid"]]'):
        rule.write_text(broken)
        assert not invoke(prompt="Ordinary work")
        assert invoke(prompt="/hub:delegate " + marker)["decision"] == "block"
        assert command("reply", marker)["decision"] == "block"
    rule.unlink()
    assert not invoke(prompt="Ordinary work")
    assert command("delegate", marker)["decision"] == "block"
    assert '"stopped":true' in command("control", "stop")["hookSpecificOutput"]["additionalContext"]
    assert (
        '"stopped":true' in command("control", "status")["hookSpecificOutput"]["additionalContext"]
    )


@pytest.mark.parametrize("broken", [False, True])
def test_emergency_stop_precedes_notice_even_if_guard_write_fails(inbox, broken):
    desk, _, _, _ = inbox
    folder = desk.home / "plugin/turns"
    if broken:
        folder.rename(folder.with_name("old-turn-state"))
        folder.write_text("unusable", encoding="utf8")

    def invoke(mode):
        event = {
            "hook_event_name": "UserPromptExpansion",
            "session_id": desk.sid,
            "cwd": str(desk.root),
            "command_source": "plugin",
            "expansion_type": "slash_command",
            "command_name": "hub:control",
            "command_args": mode,
        }
        if broken:
            event["prompt_id"] = str(uuid.uuid4())
        result = subprocess.run(
            [NODE, str(HOOK)],
            env={**os.environ, "TEAM_HUB_HOME": str(desk.home)},
            cwd=desk.root,
            input=json.dumps(event).encode(),
            capture_output=True,
            timeout=5,
            check=True,
        )
        return json.loads(result.stdout)

    assert invoke("stop")["decision"] == "block"
    assert invoke("resume")["decision"] == "block"
    if broken:
        folder.unlink()
    assert desk.command("control", "status")["stopped"]
    assert not desk.command("control", "resume")["stopped"]


def test_stop_invalidates_late_approved_post_and_fails_closed_on_missing_prompt(inbox):
    desk, sender, _, key = inbox
    turn = str(uuid.uuid4())
    submit(desk, turn, "/hub:inbox 接单 " + key)
    assert desk.command("inbox", "接单 " + key, prompt_id=turn)["ready"]
    accept = skill("accept", letter_id=key, version=2)
    assert not before(desk, turn, "Skill", accept)
    with listener(desk, {}, "Stop", prompt_id=turn) as stop:
        assert stop.wait(timeout=4) == 0
    denied(before(desk, turn, "Skill", accept))
    assert "error" in after(desk, turn, accept)
    assert sender.get(f"letters/{key}").json()["state"] == "open"
    assert not list(desk.home.glob("plugin/*/drafts/*/*.json"))
    assert desk.command("control", "start " + key, prompt_id=None)["blocked"]
    assert sender.get(f"letters/{key}").json()["state"] == "open"


def test_control_stop_is_local_first_when_hub_unreachable(tmp_path, monkeypatch):
    import socket

    desk = Desk(tmp_path, "offline")
    monkeypatch.setenv("AGENT_DESK_SESSION", "off")
    # A bound but non-listening local port produces connection refusal.
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        conf = desk.home / "plugin" / "connection.json"
        conf.parent.mkdir(parents=True)
        conf.write_text(
            json.dumps(
                {
                    "url": f"http://127.0.0.1:{sock.getsockname()[1]}",
                    "token": "plug_" + "z" * 43,
                    "member": "a" * 32,
                    "connection": "b" * 32,
                }
            )
        )
        assert desk.command("control", "on")["web"]
        with listener(desk, {}, "SessionStart") as web:
            deadline = time.monotonic() + 4
            while not list(desk.home.glob("plugin/*/listeners/*.json")):
                assert time.monotonic() < deadline
                time.sleep(0.05)
            status = desk.command("control", "stop")
            assert status["stopped"] and status["remote"] is False
            assert "远端待核实" in desk.system_message
            assert web.wait(timeout=5) == 0 and not web.stderr.read()
        assert desk.command("control", "status")["remote"] is False
        assert not desk.command("control", "resume")["enabled"]


def test_stop_during_web_reservation_discards_late_response(inbox, people, monkeypatch):
    from hub import handoff

    desk, sender, _, key = inbox
    route = desk.command("control", "on")["route"]
    original = handoff.Handoffs.poll
    accepted = threading.Event()
    finish = threading.Event()

    def delayed(self, db, user, body):
        result = original(self, db, user, body)
        if result["start"]:
            accepted.set()
            assert finish.wait(timeout=7)
        return result

    monkeypatch.setattr(handoff.Handoffs, "poll", delayed)
    with listener(desk, {}, "SessionStart") as active:
        button = await_button(people[2], key)
        click(people[2], key, button).raise_for_status()
        try:
            assert accepted.wait(timeout=7)
            safety(desk, "stop", route)
            safety(desk, "resume", route)
        finally:
            finish.set()
        assert active.wait(timeout=6) == 0 and not active.stderr.read()
    item = sender.get(f"plugin/{key}/envelope").raise_for_status().json()
    assert item["state"] == "open" and not item["accepted"] and not item["picked_at"]
    assert not desk.command("control")["web"]


def test_end_during_local_transaction_and_older_end_after_resume(inbox, people):
    desk, _, _, key = inbox
    desk.command("control", "on")
    record = runtime_file(desk)
    lock = Path(str(record) + ".lock")
    old = str(uuid.uuid4())
    with listener(desk, {}, "SessionStart") as original:
        await_button(people[2], key)
        submit(desk, old, "ordinary")
        lock.mkdir()
        try:
            run_hook(desk, "session", "SessionEnd", prompt_id=old)
            assert original.wait(timeout=5) == 0 and not original.stderr.read()
        finally:
            lock.rmdir()
    run_hook(desk, "start", "SessionStart", source="resume")
    assert not desk.command("control")["enabled"]
    current = str(uuid.uuid4())
    submit(desk, current, "new ordinary input")
    run_hook(desk, "session", "SessionEnd", prompt_id=old, reason="other")
    state = json.loads(record.read_bytes())
    assert state["busy"] and not state.get("ended")


def test_model_cannot_choose_human_skill_or_change_pause_action(inbox):
    desk, _, role, _ = inbox
    turn = str(uuid.uuid4())
    submit(desk, turn, "Ordinary work")
    for name in ("control", "agent", "inbox", "confirm", "watch", "reply", "delegate"):
        denied(before(desk, turn, "Skill", {"skill": "hub:" + name, "args": "test"}))
    assert not before(desk, turn, "Skill", {"skill": "another:plugin", "args": "ok"})
    turn = str(uuid.uuid4())
    assert desk.command("agent", "暂停 " + role["agent_id"], prompt_id=turn)["ready"]
    allowed = {"agent_id": role["agent_id"], "version": 1, "paused": True}
    for extra in ({"paused": False}, {"mission": "other"}, {"agent_id": "f" * 32}):
        request = skill("update", **{**allowed, **extra})
        denied(before(desk, turn, "Skill", request))
        assert "error" in after(desk, turn, request)
    # Three distinct denied updates close the old turn, even for a later
    # valid request. Only a fresh human command can authorize the change.
    denied(before(desk, turn, "Skill", skill("update", **allowed)))
    assert "error" in after(desk, turn, skill("update", **allowed))
    turn = str(uuid.uuid4())
    assert desk.command("agent", "暂停 " + role["agent_id"], prompt_id=turn)["ready"]
    preview = after(desk, turn, skill("update", **allowed))
    assert preview["local_preview"] and desk.confirm(preview)["role"]["paused"]


def test_repeat_submit_cannot_revive_an_unused_preview_grant(inbox):
    desk, sender, _, key = inbox
    prompt = str(uuid.uuid4())
    text = "/hub:inbox 接单 " + key
    submit(desk, prompt, text)
    assert desk.command("inbox", "接单 " + key, prompt_id=prompt)["ready"]
    accept = skill("accept", letter_id=key, version=2)
    assert not before(desk, prompt, "Skill", accept)
    submit(desk, str(uuid.uuid4()), "Unrelated later turn")
    denied(before(desk, prompt, "Skill", accept))
    submit(desk, prompt, text)
    denied(before(desk, prompt, "Skill", accept))
    assert "error" in after(desk, prompt, accept)
    assert not list(desk.home.glob("plugin/*/drafts/*/*.json"))
    assert sender.get(f"letters/{key}").json()["state"] == "open"
