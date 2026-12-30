"""Browser approval, optional screen handoff, and one wake per accepted question."""

import json
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest
from conftest import PASSWORD
from desk_screen import screen_bridge
from handoff_client import OWNER, confirm, enroll, pickup, poll, reserve
from test_agents import CARD, register, session, task
from test_desk_control import REPO, listener, requires_bridge, setup, topics
from test_native_plugin import NODE, Desk
from test_plugin import pair
from test_watch import decide, release, send

from hub import handoff


def alerts(actor, cursor=None):
    return actor.post("letters/alerts", json={"cursor": cursor}).raise_for_status().json()


def offer(human, key):
    return human.get("letters/" + key).raise_for_status().json().get("handoff")


def click(human, key, button, **extra):
    return human.post(
        "letters/" + key + "/start", json={"offer": button["offer"], "version": 2, **extra}
    )


def test_browser_alerts_are_private_actionable_and_not_just_badge_deltas(lab, people):
    admin, a, b = people
    src = session(lab, pair(lab, a)["token"], "a" * 64)
    dst = session(lab, pair(lab, b)["token"], "b" * 64)
    other = session(lab, pair(lab, b)["token"], "c" * 64)
    agent = register(dst)
    second = register(other, name="Second")
    initial = alerts(b)
    assert initial == {"self": b.me["id"], "total": 0, "cursor": "0", "notices": {}}
    first = send(src, agent)
    next_key = send(src, second)
    assert alerts(b)["notices"] == {}  # opening a tab sets a baseline
    batch = alerts(b, initial["cursor"])
    assert batch["notices"] == {"received": 2} and batch["total"] == 2
    assert all(v not in str(batch) for v in (CARD["name"], task(agent)["topic"], "ABCD-secret"))
    assert not alerts(b, batch["cursor"])["notices"]
    assert not alerts(a, "0")["notices"]
    assert alerts(admin, batch["cursor"])["cursor"] == "0"
    assert dst.post("letters/alerts", json={}).status_code == 403
    assert b.post("letters/alerts", json={"cursor": "invalid"}).status_code == 422
    decide(dst, first, "accept", 2)
    release(dst, first)
    assert alerts(a, "0")["notices"] == {"answered": 1}
    send(src, agent)
    update = alerts(b, batch["cursor"])
    assert update["total"] == batch["total"] == 2 and update["notices"] == {"received": 1}
    decide(src, next_key, "cancel", 2)
    assert not alerts(b, update["cursor"])["notices"]
    decide(src, first, "done", 4)
    assert alerts(a)["cursor"] == "0"  # closed ids cannot surface from alerts


def test_one_browser_click_one_original_role_and_no_content(lab, people):
    admin, a, b = people
    src = session(lab, pair(lab, a)["token"], "a" * 64)
    grant = pair(lab, b, True)
    dst = session(lab, grant["token"], "b" * 64)
    other = session(lab, grant["token"], "c" * 64)
    agent = register(dst)
    unrelated = register(other, name="Different project")
    key = send(src, agent)
    another = send(src, unrelated)
    assert not offer(b, key)
    lease = enroll(dst)
    assert poll(dst, lease) is None
    button = offer(b, key)
    assert set(button) == {"offer", "queued_until"} and not button["queued_until"]
    assert not offer(a, key) and not offer(b, another)
    other_lease = enroll(other)
    assert poll(other, other_lease) is None
    assert offer(b, another)["offer"] != button["offer"]
    assert click(b, another, button).status_code == 409
    assert click(b, key, button, version=1).status_code == 409
    assert click(b, key, button, action="reply").status_code == 422
    screen = lab.client(grant["screen"])
    for actor in (src, dst, other, admin, a, screen, lab.client(lab.token(b))):
        assert click(actor, key, button).status_code in (401, 403, 404)
    for actor in (admin, b, screen, lab.client(grant["token"]), lab.client(lab.token(b))):
        assert actor.post(
            "plugin/control", json={"listener": OWNER, "busy": False}
        ).status_code in (
            401,
            403,
        )
    assert not dst.post("plugin/control", json={"listener": OWNER, "busy": "false"}).is_success
    with ThreadPoolExecutor(max_workers=3) as pool:
        clicks = list(pool.map(lambda _: click(b, key, button).raise_for_status().json(), range(3)))
    assert clicks[0] == clicks[1] == clicks[2]
    assert offer(b, key)["queued_until"] == clicks[0]["queued_until"]
    assert poll(dst, lease, True) is None and poll(other, other_lease) is None
    assert dst.get("letters/" + key).status_code == 404
    with ThreadPoolExecutor(max_workers=2) as pool:
        starts = list(pool.map(lambda _: poll(dst, lease), range(2)))
    (booking,) = [start for start in starts if start]
    assert booking["id"] == key and booking["agent"] == agent["agent_id"]
    assert b.get("letters/" + key).json()["state"] == "open"
    assert offer(b, key)["reserved"] and poll(dst, lease) is None
    accepted = confirm(dst, booking).raise_for_status().json()
    assert accepted["state"] == "accepted" and accepted["version"] == 3
    assert click(b, key, button).status_code == 409
    assert poll(dst, lease) is None
    state = b.get("letters/" + key).json()
    assert state["state"] == "accepted" and not state["picked_at"]
    assert "handoff" not in state
    assert other.post(f"letters/{key}/read").status_code == 404
    assert dst.post(f"letters/{key}/read").status_code == 409
    assert pickup(dst, accepted).json()["question"] == "ABCD-secret"
    assert pickup(dst, accepted).status_code == 409
    assert src.post("letters/" + key + "/read").json()["answer"] is None
    for viewer in (a, b):
        for path in ("letters", "letters/" + key):
            text = viewer.get(path).text
            assert all(
                v not in text
                for v in (task(agent)["topic"], "ABCD-secret", "b" * 64, OWNER, grant["connection"])
            )


def test_buttons_are_per_question_and_login_with_fifo_delivery(lab, people):
    _, a, b = people
    src = session(lab, pair(lab, a)["token"], "a" * 64)
    dst = session(lab, pair(lab, b)["token"], "b" * 64)
    agent = register(dst)
    other = register(dst, name="同会话的另一个角色")
    first, second, third = send(src, agent), send(src, other), send(src, agent)
    lease = enroll(dst)
    assert poll(dst, lease) is None
    one, two, three = [offer(b, key) for key in (first, second, third)]
    assert len({item["offer"] for item in (one, two, three)}) == 3
    for key in (second, third):
        assert click(b, key, one).status_code == 409
    another_login = lab.client()
    another_login.post(
        "login", json={"handle": b.me["handle"], "password": PASSWORD}
    ).raise_for_status()
    assert click(another_login, first, one).status_code == 409
    for key, item in ((second, two), (first, one), (third, three)):
        click(b, key, item).raise_for_status()
    decide(src, first, "cancel", 2)
    assert poll(dst, lease, True) is None
    for letter, target in ((second, other), (third, agent)):
        booking = poll(dst, lease)
        assert booking["id"] == letter and booking["agent"] == target["agent_id"]
        assert poll(dst, lease) is None
        accepted = confirm(dst, booking).raise_for_status().json()
        pickup(dst, accepted).raise_for_status()
    assert poll(dst, lease) is None
    assert src.get(f"plugin/{first}/envelope").json()["state"] == "cancelled"


def test_web_touch_and_manual_share_one_acceptance_even_if_all_confirm(lab, people):
    _, a, b = people
    src = session(lab, pair(lab, a)["token"], "a" * 64)
    grant = pair(lab, b, True)
    dst = session(lab, grant["token"], "b" * 64)
    screen = lab.client(grant["screen"])
    topics(b)
    agent = register(dst)
    lease = enroll(dst, device=True)
    assert poll(dst, lease) is None

    def feed():
        return screen.get("desk", headers={"X-Desk-Feed": "2"}).json()["team"]["feed"]

    for order in ("web", "touch", "manual", "simultaneous"):
        key = send(src, agent)
        row = feed()
        button = offer(b, key)
        click(b, key, button).raise_for_status()
        bookings = {
            "web": poll(dst, lease),
            "touch": reserve(dst, key, stream=row["stream"], **lease).raise_for_status().json(),
            "manual": reserve(dst, key).raise_for_status().json(),
        }
        assert b.get("letters/" + key).json()["state"] == "open"
        if order == "simultaneous":
            with ThreadPoolExecutor(max_workers=3) as pool:
                outcomes = list(pool.map(lambda x: confirm(dst, x), bookings.values()))
        else:
            outcomes = [confirm(dst, bookings[order])]
            outcomes.extend(confirm(dst, item) for name, item in bookings.items() if name != order)
            assert outcomes[0].is_success
        assert sorted(r.status_code for r in outcomes) == [200, 409, 409]
        (accepted,) = [r.json() for r in outcomes if r.is_success]
        winner = next(v for v in bookings.values() if v["operation"] == accepted["operation"])
        again = confirm(dst, winner).raise_for_status().json()
        assert again["duplicate"] and "pickup" not in again and again["version"] == 3
        assert not offer(b, key) and click(b, key, button).status_code == 409
        assert poll(dst, lease) is None and reserve(dst, key).status_code == 409
        assert feed()["in"][0]["stage"] == "accepted"
        progress = b.get("letters/" + key).json()
        assert progress["state"] == "accepted" and progress["version"] == 3
        with ThreadPoolExecutor(max_workers=2) as pool:
            reads = list(pool.map(lambda item: pickup(dst, item), (accepted, accepted)))
        assert sorted(r.status_code for r in reads) == [200, 409]
        assert feed()["in"][0]["stage"] == "working"
        assert b.get("letters/" + key).json()["picked_at"]
        release(dst, key)
        assert feed()["in"][0]["stage"] == b.get("letters/" + key).json()["state"] == "replied"
        with lab.store.connect() as db:
            assert (
                db.execute(
                    "SELECT count(*) FROM history WHERE letter=? AND action='accept'", (key,)
                ).fetchone()[0]
                == 1
            )


@pytest.mark.parametrize(
    "reason",
    (
        "cancel",
        "pause",
        "replaced",
        "disabled",
        "logout",
        "connection",
        "timeout",
        "lease",
        "expired",
    ),
)
def test_stale_approvals_do_not_wake(lab, people, reason, monkeypatch):
    _, a, b = people
    src = session(lab, pair(lab, a)["token"], "a" * 64)
    grant = pair(lab, b)
    dst = session(lab, grant["token"], "b" * 64)
    agent = register(dst)
    key = send(src, agent)
    if reason == "timeout":
        monkeypatch.setattr(handoff, "QUEUE_TTL", 1)
    lease = enroll(dst)
    assert poll(dst, lease) is None
    button = offer(b, key)
    click(b, key, button).raise_for_status()
    if reason == "cancel":
        decide(src, key, "cancel", 2)
    if reason == "pause":
        for version, paused in enumerate((True, False), 1):
            dst.put(
                "agents/" + agent["agent_id"],
                json={**CARD, "version": version, "paused": paused},
            ).raise_for_status()
        assert click(b, key, button).status_code == 409
    if reason == "replaced":
        lease = enroll(dst, owner="1" * 32)
        assert poll(dst, lease) is None
        assert click(b, key, button).status_code == 409
    if reason == "disabled":
        dst.post("plugin/control/off", json=lease).raise_for_status()
        assert offer(b, key) is None
    if reason == "logout":
        b.post("logout").raise_for_status()
    if reason == "connection":
        b.delete("tokens/" + grant["connection"]).raise_for_status()
        assert not offer(b, key)
        assert click(b, key, button).status_code == 409
        dst = session(lab, pair(lab, b)["token"], "b" * 64)
    if reason in ("timeout", "lease"):
        later = handoff.now() + (handoff.LEASE + 1 if reason == "lease" else 2)
        monkeypatch.setattr(handoff, "now", lambda: later)
    if reason == "expired":
        with lab.store.connect(write=True) as db:
            db.execute("UPDATE letters SET expires=1 WHERE id=?", (key,))
    if reason in ("connection", "lease", "disabled"):
        assert dst.post("plugin/control", json={**lease, "busy": False}).status_code == 409
    else:
        assert poll(dst, lease) is None
    assert src.get(f"plugin/{key}/envelope").json()["accepted"] is None


def await_button(person, key):
    until = time.monotonic() + 8
    while time.monotonic() < until:
        button = offer(person, key)
        if button:
            return button
        time.sleep(0.1)
    pytest.fail("the original terminal did not register")


@pytest.mark.skipif(not NODE, reason="Node.js required")
def test_hardware_free_control_handles_a_busy_turn_and_stops_at_draft(
    tmp_path, lab, people, monkeypatch
):
    _, a, b = people
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    desk = Desk(tmp_path, "web")
    desk.pair(lab, b)
    env = {"CLAUDE_CONFIG_DIR": str(tmp_path / "isolated")}
    agent = desk.confirm(desk.run("create", **CARD, instructions="LOCAL_ONLY"))["role"]
    src = session(lab, pair(lab, a)["token"], "a" * 64)
    key = send(src, agent)
    assert not desk.command("watch", "off")["enabled"]
    assert "error" in desk.run("control", value="on")
    assert not desk.command("control", "on", agent_type="child")
    assert not desk.command("control", "on", command_source="projectSettings")
    assert not desk.command("control")["enabled"]
    settings = desk.command("control", "on")
    assert settings["enabled"] and settings["web"] and not settings["device"]
    assert not desk.command("control", session_id=str(uuid.uuid4()))["enabled"]
    assert not (desk.home / "desk-link.json").exists()
    with listener(desk, env, "SessionStart") as busy:
        button = await_button(b, key)
        desk.hook(
            {
                "hook_event_name": "UserPromptSubmit",
                "prompt": "ordinary work",
                "prompt_id": str(uuid.uuid4()),
            }
        )
        click(b, key, button).raise_for_status()
        assert desk.command("control", "on") == settings
        time.sleep(0.6)
        assert busy.poll() is None and offer(b, key)["queued_until"]
        assert src.get(f"plugin/{key}/envelope").json()["state"] == "open"
        with listener(desk, env) as idle:
            assert idle.wait(timeout=6) == 2
            text = idle.stderr.read().decode()
            assert text.startswith("HUB_WAKE " + key) and "TeamHub" in text
            assert all(v not in text for v in ("LOCAL_ONLY", "ABCD-secret", CARD["name"], desk.sid))
        assert busy.wait(timeout=4) == 0
    turn = desk.notify(text)
    assert "error" in desk.model(turn, "read", letter_id="0" * 32)
    assert "error" in desk.model(turn, "inbox")
    item = desk.model(turn, "read", letter_id=key)
    assert item["local_instructions"] == "LOCAL_ONLY" and item["letter"]["picked_at"]
    preview = desk.model(turn, "reply", letter_id=key, version=3, answer="Only a draft")
    assert preview["local_preview"]
    assert src.post("letters/" + key + "/read").json()["answer"] is None
    assert "error" in desk.model(turn, "confirm", code=preview["confirm"].split()[-1])
    assert not desk.command("watch")["enabled"]
    with listener(desk, env) as idle:
        another = send(src, agent)
        button = await_button(b, another)
        assert not desk.command("control", "off")["enabled"]
        assert idle.wait(timeout=5) == 0
        assert click(b, another, button).status_code == 409
    assert desk.confirm(preview)["state"] == "replied"


@pytest.mark.skipif(not NODE, reason="Node.js required")
def test_one_control_grant_for_web_and_pinned_screen_is_independent_of_watch(tmp_path, lab, people):
    _, _, b = people
    desk = Desk(tmp_path, "channels")
    desk.pair(lab, b, True)
    assert desk.command("watch", "on")["registered"]
    assert not desk.command("control", "status")["enabled"]
    settings = desk.command("control", "on")
    assert settings["enabled"] and settings["device"] and settings["web"]
    assert "error" in desk.command("control", "web")
    assert desk.command("control", "status") == settings
    # Removing or replacing the paired screen cannot take down web control or
    # confer the old approval on another screen.
    link = desk.home / "desk-link.json"
    original = link.read_bytes()
    link.unlink()
    web = desk.command("control", "status")
    assert web["web"] and not web["device"]
    link.write_text("{")
    assert desk.command("control", "status") == web
    other = json.loads(original)
    other["token"] = "screen_" + "Z" * 43
    link.write_text(json.dumps(other))
    assert desk.command("control", "status") == web
    link.write_bytes(original)
    assert desk.command("control", "status") == settings
    (grant,) = desk.home.glob("**/control/*.json")
    data = json.loads(grant.read_bytes())
    # Upgrading cannot silently widen an older single-surface approval.
    grant.write_text(json.dumps({k: v for k, v in data.items() if k != "web"}))
    legacy = desk.command("control", "status")
    assert legacy["device"] and not legacy["web"]
    grant.write_text(json.dumps({k: v for k, v in data.items() if k != "screen"}))
    assert desk.command("control", "status") == web
    assert desk.command("control", "on") == settings
    # A crashed listener must not prevent the user from revoking permission.
    record = grant.parent.parent / "listeners" / grant.name
    record.parent.mkdir(exist_ok=True)
    record.write_text("{")
    assert not desk.command("control", "off")["enabled"]
    assert not record.exists() and not grant.exists()
    assert desk.command("watch", "status")["registered"]
    assert (desk.home / "desk-link.json").is_file()


@pytest.mark.skipif(not NODE, reason="Node.js required")
def test_paired_but_offline_screen_does_not_block_web(tmp_path, lab, people):
    _, a, b = people
    desk = Desk(tmp_path, "offline")
    desk.pair(lab, b, True)
    agent = desk.confirm(desk.run("create", **CARD))["role"]
    src = session(lab, pair(lab, a)["token"], "a" * 64)
    key = send(src, agent)
    assert desk.command("control", "on")["device"]
    with listener(desk, {"CLAUDE_CONFIG_DIR": str(tmp_path / "no bridge")}) as proc:
        button = await_button(b, key)
        (desk.home / "desk-link.json").unlink()
        click(b, key, button).raise_for_status()
        assert proc.wait(timeout=8) == 2
        assert proc.stderr.read().decode().startswith("HUB_WAKE " + key)
    assert b.get("letters/" + key).json()["state"] == "accepted"
    assert desk.command("control", "status")["web"]


@requires_bridge
def test_bridge_disappearing_during_web_accept_does_not_swallow_wake(
    tmp_path, lab, people, monkeypatch
):
    desk, src, _, sent, env = setup(tmp_path, lab, people)
    b, key = people[2], sent["id"]
    assert desk.command("control", "on")["web"]
    with screen_bridge(REPO, desk, [env]) as dev:
        relay_key = Path(env["CLAUDE_CONFIG_DIR"]) / f".agent-desk-interaction-{dev.port}.key"
        original = handoff.Handoffs.poll

        def remove_key_at_accept(self, db, user, body):
            response = original(self, db, user, body)
            if response["start"]:
                relay_key.unlink()
            return response

        monkeypatch.setattr(handoff.Handoffs, "poll", remove_key_at_accept)
        with listener(desk, env) as proc:
            dev.button(sent, "start")
            click(b, key, dev.wait(lambda: offer(b, key))).raise_for_status()
            dev.wait(lambda: proc.poll() is not None)
            assert not relay_key.exists()
            assert proc.returncode == 2 and proc.stderr.read().decode().startswith(
                "HUB_WAKE " + key
            )
            assert (
                not offer(b, key) and src.post("letters/" + key + "/read").json()["answer"] is None
            )


@requires_bridge
def test_web_click_waits_for_touch_review_then_starts_once(tmp_path, lab, people, monkeypatch):
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    desk, src, task_data, first, env = setup(tmp_path, lab, people)
    b = people[2]
    key = first["id"]
    assert not desk.command("watch", "off")["enabled"]
    assert desk.command("control", "on")["web"]
    with screen_bridge(REPO, desk, [env]) as dev:
        with listener(desk, env, "SessionStart") as first_turn:
            handle = dev.button(first, "start")
            button = dev.wait(lambda: offer(b, key))
            click(b, key, button).raise_for_status()
            dev.wait(lambda: first_turn.poll() is not None)
            assert first_turn.returncode == 2
            feedback = first_turn.stderr.read().decode()
            assert feedback.startswith("HUB_WAKE " + key)
            dev.tap(handle, "start", repeat=2)
            assert not dev.row(first).get("op", {}).get("ticket")
        turn = desk.notify(feedback)
        delivery = desk.model(turn, "read", letter_id=key)
        item = delivery["letter"]
        assert delivery["model_context"] and item["question"] == task_data["question"]
        assert delivery["local_instructions"] == "Never send local notes"
        draft = desk.model(
            turn, "reply", letter_id=key, version=item["version"], answer="Review me"
        )
        assert draft["local_preview"]
        other = send(
            src, {"agent_id": task_data["agent_id"], "version": task_data["agent_version"]}
        )
        assert other != key
        with listener(desk, env) as next_turn:
            preview = dev.review(first)
            assert preview["answer"] == "Review me"
            click(b, other, dev.wait(lambda: offer(b, other))).raise_for_status()
            # Wait through a full website polling interval with the draft open.
            deadline = time.monotonic() + 5
            dev.wait(lambda: time.monotonic() >= deadline)
            assert dev.frame["team"]["feed"]["review"]["send"] == preview["send"]
            assert next_turn.poll() is None and offer(b, other)["queued_until"]
            assert b.get("letters/" + other).json()["state"] == "open"
            dev.tap(preview["send"], "send", repeat=2)
            dev.wait(lambda: dev.row(first)["stage"] == "replied")
            assert b.get("letters/" + key).json()["state"] == "replied"
            assert src.post("letters/" + key + "/read").json()["answer"] == "Review me"
            dev.wait(lambda: next_turn.poll() is not None)
            assert next_turn.returncode == 2
            assert next_turn.stderr.read().decode().startswith("HUB_WAKE " + other)
            assert not offer(b, other) and "error" in desk.confirm(draft)


@requires_bridge
def test_busy_touch_and_web_for_same_letter_cannot_double_wake(tmp_path, lab, people, monkeypatch):
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    desk, src, _, sent, env = setup(tmp_path, lab, people)
    b, key = people[2], sent["id"]
    assert not desk.command("watch", "off")["enabled"]
    assert desk.command("control", "on")["device"]
    with screen_bridge(REPO, desk, [env]) as dev:
        with listener(desk, env, "SessionStart") as busy:
            dev.button(sent, "start")
            button = dev.wait(lambda: offer(b, key))
            desk.hook(
                {
                    "hook_event_name": "UserPromptSubmit",
                    "prompt": "ordinary work",
                    "prompt_id": str(uuid.uuid4()),
                }
            )
            handle = dev.button(sent, "queue")
            dev.tap(handle, "start")
            click(b, key, button).raise_for_status()
            dev.wait(lambda: dev.row(sent).get("op", {}).get("action") == "queued")
            assert busy.poll() is None and offer(b, key)["queued_until"]
            with listener(desk, env) as idle:
                dev.wait(lambda: idle.poll() is not None)
                feedback = idle.stderr.read().decode()
                assert idle.returncode == 2 and feedback.count("HUB_WAKE ") == 1
                assert busy.wait(timeout=4) == 0 and not busy.stderr.read()
            assert click(b, key, button).status_code == 409 and not offer(b, key)
        turn = desk.notify(feedback)
        delivery = desk.model(turn, "read", letter_id=key)
        item = delivery["letter"]
        assert delivery["model_context"] and item["question"] == "ABCD-secret"
        assert delivery["local_instructions"] == "Never send local notes"
        assert desk.model(turn, "reply", letter_id=key, version=item["version"], answer="Once")[
            "local_preview"
        ]
        with listener(desk, env) as again:
            dev.button(sent, "review")
            dev.tap(handle, "start", repeat=2)
            assert desk.command("control", "off")["enabled"] is False
            assert again.wait(timeout=5) == 0 and not again.stderr.read()
            assert src.post("letters/" + key + "/read").json()["answer"] is None


@pytest.mark.skipif(not NODE, reason="Node.js required")
def test_single_use_command_only_from_recipient_human_in_exact_session(
    tmp_path, lab, people, monkeypatch
):
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    _, a, b = people
    desk = Desk(tmp_path, "manual")
    desk.pair(lab, b)
    agent = desk.confirm(desk.run("create", **CARD))["role"]
    src = session(lab, pair(lab, a)["token"], "a" * 64)
    key = send(src, agent)
    command = "start " + key
    assert not desk.command("control", command, command_source="projectSettings")
    assert not desk.command("control", command, agent_id="child")
    assert "error" in desk.command("control", command, session_id=str(uuid.uuid4()))
    assert "error" in desk.command("control", command + " extra")
    assert "error" in desk.run("start", letter_id=key)
    assert src.get(f"plugin/{key}/envelope").json()["state"] == "open"
    received = desk.command("control", command)
    assert received["start"] and received["letter"]["question"] == "ABCD-secret"
    assert received["letter"]["picked_at"] and not desk.command("control")["enabled"]
    assert desk.run("reply", letter_id=key, version=3, answer="Draft")["local_preview"]
    assert "error" in desk.command("control", command)
    assert src.post("letters/" + key + "/read").json()["answer"] is None
