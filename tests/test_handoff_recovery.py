"""Pause actual loopback replies after commit, without slowing the local emergency switch."""

import asyncio
import json
import threading
import uuid
from types import SimpleNamespace

import conftest
import pytest
from desk_screen import screen_bridge
from fastapi.responses import JSONResponse
from test_agents import CARD, session
from test_desk_control import REPO, listener, requires_bridge, setup
from test_guardrails import submit
from test_handoff import await_button, click, offer
from test_native_plugin import NODE, Desk
from test_plugin import pair
from test_runtime_limits import runtime_file, safety
from test_watch import decide, send

from hub import handoff

pytestmark = pytest.mark.skipif(not NODE, reason="Node.js required")


@pytest.fixture(autouse=True)
def gate(monkeypatch):
    """Faults affect one response only. All requests still run through the real Hub."""
    monkeypatch.setenv("AGENT_DESK_SESSION", "off")
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    fault = SimpleNamespace(
        suffix=None,
        drop=False,
        reached=threading.Event(),
        release=threading.Event(),
        calls=[],
        checked=threading.Event(),
        ready=None,
    )
    factory = conftest.create_app

    def capture(*args, **kwargs):
        app = factory(*args, **kwargs)

        @app.middleware("http")
        async def after_commit(request, next_handler):
            response = await next_handler(request)
            if request.method != "POST":
                return response
            path = request.url.path
            fault.calls.append(path.rsplit("/", 1)[-1])
            if path.endswith("/ready"):
                fault.ready = response.status_code
                fault.checked.set()
            if not fault.suffix or not path.endswith(fault.suffix) or response.status_code != 200:
                return response
            fault.suffix = None
            fault.reached.set()
            if fault.drop:
                return JSONResponse({}, status_code=503)
            assert await asyncio.to_thread(fault.release.wait, 8)
            return response

        return app

    monkeypatch.setattr(conftest, "create_app", capture)
    try:
        yield fault
    finally:
        fault.release.set()


@pytest.fixture
def inbox(tmp_path, lab, people):
    _, alice, bob = people
    desk = Desk(tmp_path, "handoff")
    desk.pair(lab, bob)
    agent = desk.confirm(desk.run("create", **CARD))["role"]
    src = session(lab, pair(lab, alice)["token"], "a" * 64)
    key = send(src, agent)
    route = desk.command("control", "on")["route"]
    return desk, bob, src, key, route


def status(src, key):
    return src.get(f"plugin/{key}/envelope").raise_for_status().json()


def manual(desk, key):
    prompt = uuid.uuid4().hex
    submit(desk, prompt, "/hub:control start " + key)
    result = desk.command("control", "start " + key, prompt_id=prompt)
    assert result["model_context"] and result["letter"]["question"] == "ABCD-secret"
    assert result["letter"]["picked_at"] and result["letter"]["version"] == 3
    return prompt


def test_missing_registration_response_requires_explicit_reenrollment(inbox, gate):
    desk, bob, src, key, _ = inbox
    gate.suffix = "/control/register"
    gate.drop = True
    with listener(desk, {}, "SessionStart") as active:
        assert gate.reached.wait(timeout=6)
        assert active.wait(timeout=6) == 0 and not active.stderr.read()
    assert not offer(bob, key)
    assert not desk.command("control", "status")["enabled"]
    assert gate.calls.count("register") == gate.calls.count("prepare") == 1
    assert gate.calls.count("off") == 1 and "confirm" not in gate.calls
    assert desk.command("control", "on")["enabled"]
    with listener(desk, {}, "SessionStart") as active:
        assert await_button(bob, key) and gate.calls.count("register") == 2
        assert not desk.command("control", "off")["enabled"]
        assert active.wait(timeout=6) == 0 and not active.stderr.read()
    assert not status(src, key)["accepted"]


def test_busy_before_poll_result_leaves_question_open(inbox, gate, monkeypatch):
    desk, bob, src, key, _ = inbox
    original = handoff.Handoffs.poll
    observed_busy = threading.Event()

    def monitor(self, db, user, body):
        result = original(self, db, user, body)
        if result["start"]:
            gate.suffix = "/plugin/control"
        if body.busy and gate.reached.is_set():
            observed_busy.set()
        return result

    monkeypatch.setattr(handoff.Handoffs, "poll", monitor)
    with listener(desk, {}, "SessionStart") as active:
        button = await_button(bob, key)
        click(bob, key, button).raise_for_status()
        try:
            assert gate.reached.wait(timeout=8)
            assert offer(bob, key)["reserved"]
            submit(desk, uuid.uuid4().hex, "ordinary work")
        finally:
            gate.release.set()
        assert observed_busy.wait(timeout=7)
        assert status(src, key)["state"] == "open" and "confirm" not in gate.calls
        assert not desk.command("control", "off")["enabled"]
        assert active.wait(timeout=6) == 0 and not active.stderr.read()
    assert click(bob, key, button).status_code == 409
    assert not status(src, key)["picked_at"] and "read" not in gate.calls


def test_default_web_wake_only_reports_a_receipt_to_the_model(inbox, gate, monkeypatch):
    monkeypatch.delenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", raising=False)
    desk, bob, src, key, _ = inbox
    with listener(desk, {}, "SessionStart") as active:
        click(bob, key, await_button(bob, key)).raise_for_status()
        assert active.wait(timeout=8) == 2
        notice = active.stderr.read().decode()
    assert "本机阅读" in notice and "起草答复" not in notice
    turn = desk.notify(notice)
    result = desk.model(turn, "read", letter_id=key)
    assert result["local_read"] and not result["displayed"]
    assert not result["local_instructions"] and result["letter"]["picked_at"]
    assert not {"question", "mission", "topic", "pickup", "answer"}.intersection(result["letter"])
    assert "ABCD-secret" not in str(result) + notice
    assert "error" in desk.model(turn, "reply", letter_id=key, version=3, answer="Unexpected")
    assert "error" in desk.model(turn, "read", letter_id=key)
    assert gate.calls.count("read") == 1 and "draft" not in gate.calls and "reply" not in gate.calls
    assert status(src, key)["state"] == "accepted"


@pytest.mark.parametrize("reason", ["logout", "withdraw"])
def test_revocation_during_confirm_response_cannot_start_a_turn(inbox, gate, reason):
    desk, bob, src, key, _ = inbox
    gate.suffix = f"/{key}/confirm"
    with listener(desk, {}, "SessionStart") as active:
        click(bob, key, await_button(bob, key)).raise_for_status()
        try:
            assert gate.reached.wait(timeout=8)
            assert status(src, key)["state"] == "accepted"
            if reason == "logout":
                bob.post("logout").raise_for_status()
            else:
                decide(src, key, "cancel", 3)
        finally:
            gate.release.set()
        assert gate.checked.wait(timeout=6) and gate.ready == 409
        assert not desk.command("control", "off")["enabled"]
        assert active.wait(timeout=6) == 0 and not active.stderr.read()
    assert gate.calls.count("confirm") == 1 and "read" not in gate.calls
    assert not status(src, key)["picked_at"]


@pytest.mark.parametrize("reason", ["became_busy", "stop", "lost"])
def test_interrupted_confirmation_never_wakes_and_can_be_resumed_manually(
    inbox, gate, reason, monkeypatch
):
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    desk, bob, src, key, route = inbox
    gate.suffix = f"/{key}/confirm"
    gate.drop = reason == "lost"
    with listener(desk, {}, "SessionStart") as active:
        click(bob, key, await_button(bob, key)).raise_for_status()
        try:
            assert gate.reached.wait(timeout=8)
            item = status(src, key)
            assert item["state"] == "accepted" and not item["picked_at"]
            if reason != "lost":
                state = json.loads(runtime_file(desk).read_bytes())
                assert state["job"]["pending"] is False
                assert "pickup" not in state["job"] and "ABCD-secret" not in str(state)
            if reason == "stop":
                safety(desk, "stop", route)
                safety(desk, "resume", route)
            elif reason == "became_busy":
                submit(desk, uuid.uuid4().hex, "ordinary work")
                desk.command("control", "off")
        finally:
            gate.release.set()
        assert active.wait(timeout=8) == 0 and not active.stderr.read()
    assert gate.calls.count("confirm") == 1 and "read" not in gate.calls
    assert not status(src, key)["picked_at"] and not offer(bob, key)
    # A fresh manual operation may reclaim the accepted job after revocation.
    turn = manual(desk, key)
    draft = desk.model(turn, "reply", letter_id=key, version=3, answer="Resumed")
    assert draft["local_preview"] and gate.calls.count("read") == 1
    assert gate.calls.count("draft") == 1 and gate.calls.count("reply") == 0
    assert status(src, key)["version"] == 3
    assert desk.confirm(draft)["state"] == "replied"
    assert src.post(f"letters/{key}/read").json()["answer"] == "Resumed"


def test_missing_read_response_stops_the_job_and_requires_new_read_authority(
    inbox, gate, monkeypatch
):
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    desk, bob, src, key, _ = inbox
    with listener(desk, {}, "SessionStart") as active:
        click(bob, key, await_button(bob, key)).raise_for_status()
        assert active.wait(timeout=8) == 2
        notice = active.stderr.read().decode()
    turn = desk.notify(notice)
    gate.suffix = f"/{key}/read"
    gate.drop = True
    assert "error" in desk.model(turn, "read", letter_id=key)
    first = status(src, key)["picked_at"]
    assert first and gate.reached.is_set()
    assert "error" in desk.model(turn, "read", letter_id=key)
    assert "error" in desk.model(turn, "reply", letter_id=key, version=3, answer="Forced")
    assert not desk.command("control", "status")["enabled"]
    assert "error" in desk.command("control", "start " + key)
    assert gate.calls.count("read") == 1 and not list(desk.home.glob("plugin/*/drafts/*/*.json"))
    new_turn = uuid.uuid4().hex
    assert desk.command("reply", key, prompt_id=new_turn)["ready"]
    item = desk.model(new_turn, "read", letter_id=key)
    assert item["model_context"] and item["letter"]["question"] == "ABCD-secret"
    assert item["letter"]["picked_at"] == first
    assert desk.model(new_turn, "reply", letter_id=key, version=3, answer="Recovered")[
        "local_preview"
    ]
    assert gate.calls.count("read") == 2 and gate.calls.count("draft") == 1


@requires_bridge
@pytest.mark.parametrize("point", ["reserve", "confirm"])
def test_device_reconnect_invalidates_a_delayed_start(tmp_path, lab, people, gate, point):
    desk, src, _, item, env = setup(tmp_path, lab, people)
    key = item["id"]
    assert desk.command("control", "on")["device"]
    with screen_bridge(REPO, desk, [env]) as dev, listener(desk, env) as active:
        ticket = dev.button(item, "start")
        gate.suffix = f"/{key}/{point}"
        dev.tap(ticket, "start")
        try:
            dev.wait(gate.reached.is_set)
            old = dev.device.relay.epoch
            dev.device.relay.disconnect()
            dev.tick(refresh=True)
            assert dev.device.relay.epoch != old
        finally:
            gate.release.set()
        if point == "reserve":
            assert dev.button(item, "start") != ticket
            dev.tap(ticket, "start")
            assert not desk.command("control", "off")["enabled"]
        dev.wait(lambda: active.poll() is not None)
        assert active.returncode == 0 and not active.stderr.read()
    assert gate.calls.count("confirm") == (point == "confirm")
    row = status(src, key)
    assert row["state"] == ("open" if point == "reserve" else "accepted")
    assert not row["picked_at"] and not gate.calls.count("read")


@requires_bridge
def test_manual_start_wins_over_a_queued_web_and_touch_start(
    tmp_path, lab, people, gate, monkeypatch
):
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    desk, src, _, item, env = setup(tmp_path, lab, people)
    key = item["id"]
    bob = people[2]
    assert desk.command("control", "on")["device"]
    with screen_bridge(REPO, desk, [env]) as dev:
        with listener(desk, env, "SessionStart") as busy:
            dev.button(item, "start")
            submit(desk, uuid.uuid4().hex, "ordinary work")
            ticket = dev.button(item, "queue")
            dev.tap(ticket, "start")
            dev.wait(lambda: dev.row(item).get("op", {}).get("action") == "queued")
            button = dev.wait(lambda: offer(bob, key))
            click(bob, key, button).raise_for_status()
            turn = manual(desk, key)
            draft = desk.model(turn, "reply", letter_id=key, version=3, answer="Manual")
            assert draft["local_preview"]
            assert click(bob, key, button).status_code == 409
            assert status(src, key)["version"] == 3
            dev.tick(refresh=True)
            with listener(desk, env) as idle:
                assert dev.button(item, "review")
                dev.tap(ticket, "start", repeat=2)
                assert busy.wait(timeout=6) == 0 and not busy.stderr.read()
                assert not desk.command("control", "off")["enabled"]
                assert idle.wait(timeout=6) == 0 and not idle.stderr.read()
        assert [gate.calls.count(name) for name in ("confirm", "read", "draft", "reply")] == [
            1,
            1,
            1,
            0,
        ]
        assert len(list(desk.home.glob("plugin/*/drafts/*/*.json"))) == 1
        assert desk.confirm(draft)["state"] == "replied"
        assert src.post(f"letters/{key}/read").json()["answer"] == "Manual"
