"""Consent, one-shot drafting, cancellation and idle listener regression checks."""

import json
import time
import uuid

import pytest
from test_agents import CARD, session
from test_desk_control import listener
from test_guardrails import after, before, run_hook, skill, submit
from test_handoff import await_button, click
from test_native_plugin import NODE, Desk
from test_plugin import pair
from test_watch import decide, send

pytestmark = pytest.mark.skipif(not NODE, reason="Node.js required")


def turn():
    return str(uuid.uuid4())


@pytest.fixture
def assignment(tmp_path, lab, people, monkeypatch):
    """Use the same public interface and loopback fixtures as the project tests."""
    _, alice, bob = people
    env = {"CLAUDE_CONFIG_DIR": str(tmp_path / "isolated"), "AGENT_DESK_SESSION": "off"}
    for key, value in env.items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    desk = Desk(tmp_path, "review")
    desk.pair(lab, bob)
    card = desk.confirm(desk.run("create", instructions="Original note", **CARD))["role"]
    desk.command("watch", "off")
    sender = session(lab, pair(lab, alice)["token"], "a" * 64)
    return desk, sender, bob, card, send(sender, card), env


def enter(desk, key):
    prompt = turn()
    submit(desk, prompt, "/hub:control start " + key)
    result = desk.command("control", "start " + key, prompt_id=prompt)
    assert result.get("start"), "Expected a manually accepted question in the fixture"
    return prompt


def denied(result):
    return bool(result and result.get("permissionDecision") == "deny")


@pytest.mark.parametrize("mode", ["ordinary", "status_other", "status_same"])
def test_opening_body_requires_read_intent(assignment, mode):
    """Looking up progress and working in the editor must not create receipts."""
    desk, sender, _, card, key, _ = assignment
    approved = desk.confirm(desk.run("accept", letter_id=key, version=2))
    assert approved["state"] == "accepted"
    prompt = turn()
    if mode == "ordinary":
        submit(desk, prompt, "Discuss the local project structure.")
    else:
        ref = send(sender, card) if mode == "status_other" else key
        submit(desk, prompt, "/hub:inbox 进度 " + ref)
        result = desk.command("inbox", "进度 " + ref, prompt_id=prompt)
        assert result.get("id") == ref
    params = skill("read", letter_id=key)
    result = {}
    if not denied(before(desk, prompt, "Skill", params)):
        result = after(desk, prompt, params) or {}
    picked = sender.get("letters/" + key).raise_for_status().json()["picked_at"]
    assert picked is None, "The plugin issued a receipt without a request to open the letter"
    assert "letter" not in result, "The model saw more than envelope metadata"


def test_preview_ends_automatic_work(assignment, monkeypatch):
    # A caller must opt into model reading before an automatic draft is legal.
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    desk, sender, _, _, key, _ = assignment
    prompt = enter(desk, key)
    assert desk.model_result["model_context"]
    params = skill("reply", letter_id=key, version=3, answer="A reviewed candidate")
    assert not denied(before(desk, prompt, "Skill", params))
    draft = after(desk, prompt, params)
    assert draft["local_preview"]
    receipt = sender.get("letters/" + key).raise_for_status().json()
    assert receipt["picked_at"] and receipt["answer"] is None
    assert not {"question", "draft", "source", "topic", "history"}.intersection(receipt)
    assert sender.post("letters/" + key + "/read").json()["answer"] is None
    read = skill("read", letter_id=key)
    blocked = [denied(before(desk, prompt, "Skill", op)) for op in (read, params)]
    assert all(blocked), "The same automatic turn may still read or replace its preview"


def test_end_retires_background_listener(assignment):
    """Simulate /clear while the interactive program stays open."""
    desk, _, bob, _, key, env = assignment
    assert desk.command("control", "on")["web"]
    with listener(desk, env, "SessionStart") as old:
        await_button(bob, key)
        run_hook(desk, "session", "SessionEnd", reason="clear")
        end = time.monotonic() + 4
        while old.poll() is None and time.monotonic() < end:
            time.sleep(0.1)
        assert old.poll() == 0, "SessionEnd left a listener running in the same parent process"


def test_late_stop_preserves_current_busy_state(assignment):
    desk, sender, bob, _, key, env = assignment
    desk.command("control", "on")
    first, second = turn(), turn()
    with listener(desk, env, "SessionStart"):
        button = await_button(bob, key)
        submit(desk, first, "First ordinary turn")
        submit(desk, second, "Newer turn still busy")
        state = next(desk.home.glob("plugin/*/listeners/*.json"))
        assert json.loads(state.read_bytes())["busy"]
        click(bob, key, button).raise_for_status()
        with listener(desk, env, "Stop", prompt_id=first) as stale:
            end = time.monotonic() + 4
            while stale.poll() is None and time.monotonic() < end:
                time.sleep(0.1)
            assert stale.returncode != 2, "A late Stop woke a turn while a newer prompt was busy"
            assert sender.get("letters/" + key).json()["state"] == "open"


def test_missing_prompt_id_does_not_lift_a_live_restriction(assignment):
    desk, _, _, _, key, _ = assignment
    prompt = enter(desk, key)
    assert denied(before(desk, prompt, "Read"))
    assert denied(before(desk, None, "Read")), "Missing turn id reverted to ordinary permissions"


def test_old_question_does_not_use_new_private_notes(assignment):
    desk, _, _, card, key, _ = assignment
    edit = desk.run(
        "update",
        agent_id=card["agent_id"],
        version=1,
        mission="Changed public role",
        instructions="Only for the replacement role",
    )
    assert desk.confirm(edit)["role"]["version"] == 2
    result = desk.command("control", "start " + key, prompt_id=turn())
    assert result.get("local_instructions") != "Only for the replacement role", (
        "An old question silently received new role instructions"
    )


def test_positive_controls_for_draft_and_cancel(assignment, monkeypatch):
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    desk, sender, _, card, key, _ = assignment
    other = send(sender, card)
    prompt = enter(desk, key)
    assert desk.model_result["model_context"]
    assert denied(before(desk, prompt, "Write"))
    assert denied(before(desk, prompt, "Skill", skill("read", letter_id=other)))
    draft = after(desk, prompt, skill("reply", letter_id=key, version=3, answer="Candidate"))
    assert draft["local_preview"]
    assert denied(before(desk, prompt, "Skill", {"skill": "hub:confirm", "args": "x"}))
    decide(sender, key, "cancel", 3)
    assert "error" in desk.confirm(draft)
    result = sender.post("letters/" + key + "/read").raise_for_status().json()
    assert result["state"] == "cancelled" and not result["answer"]
