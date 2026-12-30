"""Black-box protocol checks against the loopback Hub, using disposable browser logins."""

import uuid
from concurrent.futures import ThreadPoolExecutor
from types import SimpleNamespace

import conftest
import pytest
from handoff_client import (
    OWNER,
    confirm,
    draft_proof,
    enroll,
    pickup,
    poll,
    prepare,
    read_accepted,
    ready,
    reserve,
)
from test_agents import CARD, register, session, task
from test_desk_control import topics
from test_handoff import click, offer
from test_plugin import pair
from test_watch import decide, send

from hub import handoff


@pytest.fixture(autouse=True)
def state(monkeypatch):
    states = []
    factory = conftest.create_app

    def capture(*args, **kwargs):
        app = factory(*args, **kwargs)
        states.append(app.state)
        return app

    monkeypatch.setattr(conftest, "create_app", capture)
    return states


@pytest.fixture
def mailbox(lab, people):
    admin, a, b = people
    grant = pair(lab, b, True)
    src = session(lab, pair(lab, a)["token"], "a" * 64)
    dst = session(lab, grant["token"], "b" * 64)
    role = register(dst)
    key = send(src, role)
    return SimpleNamespace(
        src=src,
        dst=dst,
        admin=admin,
        recipient=b,
        author=a,
        role=role,
        key=key,
        grant=grant,
        screen=lab.client(grant["screen"]),
    )


def progress(box):
    return box.src.get(f"plugin/{box.key}/envelope").raise_for_status().json()


def queued(box, owner=OWNER):
    lease = enroll(box.dst, owner)
    button = offer(box.recipient, box.key)
    click(box.recipient, box.key, button).raise_for_status()
    return lease, button


def test_replaced_listener_and_late_registration_cannot_disturb_new_click(mailbox):
    box = mailbox
    old, old_button = queued(box)
    stale = prepare(box.dst, "3" * 32)
    active, button = queued(box, "1" * 32)
    assert old_button["offer"] != button["offer"]
    pending = offer(box.recipient, box.key)
    assert pending["queued_until"]
    for busy in (True, False):
        response = box.dst.post("plugin/control", json={**old, "busy": busy})
        assert response.status_code == 409
        response = box.dst.post("plugin/control", json={"listener": OWNER, "busy": busy})
        assert response.json() == {"start": None, "manual_only": True}
    data = {**stale, "web": True, "device": False}
    assert box.dst.post("plugin/control/register", json=data).status_code == 409
    box.dst.post("plugin/control/off", json=old).raise_for_status()
    assert click(box.recipient, box.key, old_button).status_code == 409
    assert offer(box.recipient, box.key) == pending
    assert poll(box.dst, active, True) is None
    booking = poll(box.dst, active)
    assert progress(box)["state"] == "open"
    accepted = confirm(box.dst, booking).raise_for_status().json()
    assert pickup(box.dst, accepted).raise_for_status().json()["picked_at"]


def test_registration_requires_a_current_route_challenge(mailbox, lab, monkeypatch):
    box = mailbox
    other = session(lab, pair(lab, box.recipient)["token"], "b" * 64)
    p = "plugin/control/register"
    body = {**prepare(box.dst), "web": True, "device": False}
    assert other.post(p, json=body).status_code == 409
    assert box.dst.post(p, json={**body, "listener": "7" * 32}).status_code == 409
    assert not offer(box.recipient, box.key)
    generation = box.dst.post(p, json=body).raise_for_status().json()
    assert box.dst.post(p, json=body).status_code == 409
    assert (
        other.post(
            "plugin/control", json={"listener": OWNER, "busy": True, **generation}
        ).status_code
        == 409
    )
    stale = {**prepare(box.dst, "6" * 32), "web": True, "device": False}
    box.dst.post("plugin/control/off", json={"listener": "6" * 32}).raise_for_status()
    assert box.dst.post(p, json=stale).status_code == 409
    late = {**prepare(box.dst, "5" * 32), "web": True, "device": False}
    later = handoff.now() + handoff.RESERVE_TTL
    monkeypatch.setattr(handoff, "now", lambda: later)
    assert box.dst.post(p, json=late).status_code == 409
    assert offer(box.recipient, box.key)


def test_legacy_manual_accept_cannot_imply_read_or_submit_authority(mailbox, lab):
    box = mailbox
    old = {"listener": OWNER, "busy": False}
    assert box.dst.post("plugin/control", json=old).json() == {"start": None, "manual_only": True}
    assert not offer(box.recipient, box.key)
    path = f"letters/{box.key}"
    accept = {"action": "accept", "version": 2}
    op = f"plugin/{box.key}/decide"
    alt = session(lab, pair(lab, box.recipient)["token"], "b" * 64)
    assert box.dst.post(op, json=accept).status_code == 409
    assert progress(box)["state"] == "open"
    accept["role_version"] = box.role["version"]
    assert box.dst.post(op, json=accept).json()["version"] == 3
    assert alt.post(op, json=accept).status_code == 409
    assert alt.post(path + "/read").status_code == 409
    assert box.dst.post(op, json=accept).status_code == 409
    assert not progress(box)["picked_at"]
    assert "question" not in box.dst.get(path).json()
    assert box.dst.post(path + "/read", json={}).status_code == 409
    assert not progress(box)["picked_at"]
    assert read_accepted(box.dst, box.key)["question"] == "ABCD-secret"
    reply = {"version": 3, "draft_version": 0, "answer": "Old manual answer"}
    assert box.dst.post(f"plugin/{box.key}/reply", json=reply).status_code == 409
    proof = draft_proof(box.dst, box.key)
    for omit in ("role_version", "draft"):
        incomplete = {**reply, **proof}
        del incomplete[omit]
        assert box.dst.post(f"plugin/{box.key}/reply", json=incomplete).status_code == 409
    assert box.src.post(path + "/read").json()["answer"] is None
    reply.update(proof)
    assert alt.post(f"plugin/{box.key}/reply", json=reply).status_code == 409
    box.dst.post(f"plugin/{box.key}/reply", json=reply).raise_for_status()
    assert "answer" not in box.src.get(path).json()
    assert box.src.post(path + "/read").json()["answer"] == "Old manual answer"


@pytest.mark.parametrize(
    "case",
    [
        "logout",
        "pause",
        "edit",
        "withdraw",
        "lease",
        "off",
        "replace",
        "crash",
        "timeout",
        "revoke",
        "expired",
    ],
)
def test_revalidate_before_commit(mailbox, lab, state, monkeypatch, case):
    box = mailbox
    lease, button = queued(box)
    booking = poll(box.dst, lease)
    assert 0 < booking["until"] - handoff.now() <= handoff.RESERVE_TTL
    assert progress(box)["version"] == 2
    if case == "logout":
        box.recipient.post("logout").raise_for_status()
    elif case in {"pause", "edit"}:
        data = {**CARD, "paused": case == "pause", "version": 1, "mission": "updated"}
        box.dst.put("agents/" + box.role["agent_id"], json=data).raise_for_status()
    elif case == "withdraw":
        decide(box.src, box.key, "cancel", 2)
    elif case == "expired":
        with lab.store.connect(write=True) as db:
            db.execute("UPDATE letters SET expires=1 WHERE id=?", (box.key,))
    elif case == "off":
        box.dst.post("plugin/control/off", json=lease).raise_for_status()
    elif case == "replace":
        enroll(box.dst, "1" * 32)
        assert click(box.recipient, box.key, button).status_code == 409
    elif case == "crash":
        # Replace the single worker's volatile state while keeping the same database.
        state[0].handoffs = handoff.Handoffs()
        assert box.dst.post("plugin/control", json={**lease, "busy": False}).status_code == 409
        assert not offer(box.recipient, box.key)
    elif case == "revoke":
        box.recipient.delete("tokens/" + box.grant["connection"]).raise_for_status()
    else:
        later = booking["until"] if case == "timeout" else handoff.now() + handoff.LEASE + 1
        monkeypatch.setattr(handoff, "now", lambda: later)
    assert confirm(box.dst, booking).status_code == (401 if case == "revoke" else 409)
    assert not progress(box)["accepted"] and not progress(box)["picked_at"]
    if case == "timeout":
        assert poll(box.dst, lease) is None
        assert click(box.recipient, box.key, button).status_code == 409
        fresh = offer(box.recipient, box.key)
        assert not fresh["queued_until"] and fresh["offer"] != button["offer"]
        click(box.recipient, box.key, fresh).raise_for_status()
        assert poll(box.dst, lease)["reservation"] != booking["reservation"]


def test_no_content_or_authority_in_a_reservation_or_ack_replay(mailbox, lab):
    box = mailbox
    lease, _ = queued(box)
    booking = poll(box.dst, lease)
    other = session(lab, pair(lab, box.recipient)["token"], "b" * 64)
    wrong = session(lab, box.grant["token"], "c" * 64)
    path = f"letters/{box.key}"
    other_key = send(box.src, box.role)
    for actor, code in [
        (other, 409),
        (wrong, 404),
        (box.src, 404),
        (box.screen, 401),
        (box.admin, 403),
        (box.recipient, 403),
    ]:
        assert confirm(actor, booking).status_code == code
    assert confirm(box.dst, {**booking, "id": other_key}).status_code == 409
    assert confirm(box.dst, booking, operation=uuid.uuid4().hex).status_code == 409
    assert confirm(box.dst, booking, reservation=uuid.uuid4().hex).status_code == 409
    assert confirm(box.dst, booking, confirmed=True).status_code == 422
    assert not progress(box)["accepted"]
    with ThreadPoolExecutor(max_workers=3) as pool:
        responses = list(
            pool.map(lambda _: confirm(box.dst, booking).raise_for_status().json(), range(3))
        )
    (accepted,) = [r for r in responses if "pickup" in r]
    assert sum(r.get("duplicate", False) for r in responses) == 2
    assert all(r["version"] == 3 for r in responses)
    assert (
        box.dst.post(
            f"plugin/{box.key}/decide", json={"action": "accept", "version": 2}
        ).status_code
        == 409
    )
    for actor in (box.dst, other, box.src):
        item = actor.get(path).raise_for_status().json()
        assert not {"question", "topic", "answer", "history", "source", "draft"}.intersection(item)
    for query in ("letters", "plugin/inbox", f"plugin/{box.key}/envelope"):
        text = box.dst.get(query).raise_for_status().text
        assert "ABCD-secret" not in text and task(box.role)["topic"] not in text
    for actor in (box.author, box.recipient):
        for hidden in (booking["reservation"], accepted["pickup"], booking["operation"]):
            assert hidden not in actor.get(path).text
    assert other.post(path + "/read", json=accepted).status_code == 422
    assert pickup(other, accepted).status_code == 409
    assert pickup(wrong, accepted).status_code == 404
    assert pickup(box.dst, accepted, pickup=booking["reservation"]).status_code == 409
    assert pickup(box.dst, accepted, operation=uuid.uuid4().hex).status_code == 409
    assert pickup(box.dst, accepted, approved=True).status_code == 422
    assert box.dst.post(path + "/read").status_code == 409
    assert ready(other, accepted).status_code == 409
    assert ready(box.dst, accepted, pickup=booking["reservation"]).status_code == 409
    assert ready(box.dst, accepted).raise_for_status().json() == {"ready": True}
    assert not progress(box)["picked_at"]
    actual = pickup(box.dst, accepted).raise_for_status().json()
    assert actual["question"] == "ABCD-secret" and actual["picked_at"]
    assert not {"answer", "source", "draft", "history", "pickup"}.intersection(actual)
    assert pickup(box.dst, accepted).status_code == 409
    assert ready(box.dst, accepted).status_code == 409
    assert "question" not in box.dst.get(path).json()
    assert "question" not in box.src.post(path + "/read").json()


@pytest.mark.parametrize(
    "case", ["logout", "stop", "replace", "pause", "withdraw", "timeout", "crash"]
)
def test_revalidate_at_actual_pickup(mailbox, state, monkeypatch, case):
    box = mailbox
    lease, _ = queued(box)
    accepted = confirm(box.dst, poll(box.dst, lease)).raise_for_status().json()
    if case == "logout":
        box.recipient.post("logout").raise_for_status()
    elif case == "stop":
        box.dst.post("plugin/control/off", json=lease).raise_for_status()
    elif case == "replace":
        enroll(box.dst, "8" * 32)
    elif case == "pause":
        for paused, version in [(True, 1), (False, 2)]:
            box.dst.put(
                "agents/" + box.role["agent_id"],
                json={**CARD, "version": version, "paused": paused},
            ).raise_for_status()
    elif case == "withdraw":
        decide(box.src, box.key, "cancel", 3)
    elif case == "timeout":
        later = handoff.now() + handoff.PICKUP_TTL + 1
        monkeypatch.setattr(handoff, "now", lambda: later)
    elif case == "crash":
        state[0].handoffs = handoff.Handoffs()
    assert ready(box.dst, accepted).status_code in (404, 409)
    assert pickup(box.dst, accepted).status_code in (404, 409)
    assert not progress(box)["picked_at"]


def test_lost_ack_and_lost_body_recover_only_on_fresh_human_action(mailbox, lab, monkeypatch):
    box = mailbox
    lease, _ = queued(box)
    booking = poll(box.dst, lease)
    lost = confirm(box.dst, booking).raise_for_status().json()
    assert progress(box)["state"] == "accepted" and not progress(box)["picked_at"]
    assert not poll(box.dst, lease)
    assert not offer(box.recipient, box.key)
    assert "pickup" not in confirm(box.dst, booking).json()
    manual = {"version": 3, "stage": "accepted"}
    assert confirm(box.dst, reserve(box.dst, box.key, **manual).json()).status_code == 409
    # Wait past the outstanding grant without waiting for real clocks in tests.
    later = handoff.now() + handoff.PICKUP_TTL + 1
    monkeypatch.setattr(handoff, "now", lambda: later)
    fresh = reserve(box.dst, box.key, **manual).raise_for_status().json()
    result = confirm(box.dst, fresh).raise_for_status().json()
    assert result["version"] == 3 and result["pickup"] != lost["pickup"]
    assert pickup(box.dst, lost).status_code == 409
    first = pickup(box.dst, result).raise_for_status().json()
    assert pickup(box.dst, result).status_code == 409
    assert reserve(box.dst, box.key, version=3, stage="working").status_code == 409
    reopen = reserve(box.dst, box.key, intent="read", version=3, stage="working").json()
    repeated = pickup(box.dst, confirm(box.dst, reopen).json()).raise_for_status().json()
    assert repeated["picked_at"] == first["picked_at"] and repeated["version"] == 3
    with lab.store.connect() as db:
        assert (
            db.execute(
                "SELECT count(*) FROM history WHERE letter=? AND action='accept'", (box.key,)
            ).fetchone()[0]
            == 1
        )


def test_touch_specific_revocation_preserves_web_and_invalidates_delayed_events(mailbox):
    box = mailbox
    topics(box.recipient)
    feed = box.screen.get("desk", headers={"X-Desk-Feed": "2"}).json()["team"]["feed"]
    lease = enroll(box.dst, device=True)
    touch = {"stream": feed["stream"], **lease}
    button = offer(box.recipient, box.key)
    click(box.recipient, box.key, button).raise_for_status()
    booking = reserve(box.dst, box.key, **touch).json()
    assert reserve(box.dst, box.key, **lease).status_code == 409
    assert reserve(box.dst, box.key, stream=feed["stream"]).status_code == 409
    assert (
        box.dst.post(
            "plugin/desk", json={"stream": feed["stream"], "generation": lease["generation"]}
        ).status_code
        == 409
    )
    topics(box.recipient, False)
    topics(box.recipient)
    assert confirm(box.dst, booking).status_code == 409
    assert reserve(box.dst, box.key, **touch).status_code == 409
    assert offer(box.recipient, box.key)["queued_until"]
    accepted = confirm(box.dst, poll(box.dst, lease)).raise_for_status().json()
    assert pickup(box.dst, accepted).raise_for_status().json()["picked_at"]


def test_reply_supersession_across_connections_no_downgrade_and_independent_letter(mailbox, lab):
    box = mailbox
    another = session(lab, pair(lab, box.recipient)["token"], "b" * 64)
    a = box.key
    b = send(box.src, box.role)
    role = {"version": 3, "role_version": 1}
    for key in (a, b):
        accepted = confirm(box.dst, reserve(box.dst, key).json()).raise_for_status().json()
        assert box.dst.post(f"plugin/{key}/draft", json=role).status_code == 409
        pickup(box.dst, accepted).raise_for_status()
    first = box.dst.post(f"plugin/{a}/draft", json=role).raise_for_status().json()
    independent = box.dst.post(f"plugin/{b}/draft", json=role).raise_for_status().json()
    latest = another.post(f"plugin/{a}/draft", json=role).raise_for_status().json()
    assert latest != first and set(latest) == {"draft"}
    for viewer in (box.recipient, box.src, box.dst):
        assert latest["draft"] not in viewer.get("letters/" + a).text
    with lab.store.connect() as db:
        assert not db.execute("SELECT 1 FROM replies").fetchone()

    def publish(actor, key, draft, answer):
        return actor.post(
            f"plugin/{key}/reply", json={**role, **draft, "draft_version": 0, "answer": answer}
        )

    for actor, old in [(box.dst, first), (box.dst, {}), (box.dst, latest), (another, independent)]:
        assert publish(actor, a, old, "Earlier").status_code == 409
    assert not box.src.post(f"letters/{a}/read").json()["answer"]
    publish(another, a, latest, "Updated").raise_for_status()
    publish(box.dst, b, independent, "Other").raise_for_status()
    assert publish(another, a, latest, "Twice").status_code == 409
    assert box.src.post(f"letters/{a}/read").json()["answer"] == "Updated"
    assert box.src.post(f"letters/{b}/read").json()["answer"] == "Other"


def test_ordinary_capabilities_stop_on_switch_to_reviewer_mode(mailbox, state):
    """Exercise the endpoint checks independently of the strict Hub's middleware."""
    box = mailbox
    lease, _ = queued(box)
    booking = poll(box.dst, lease)
    accepted = confirm(box.dst, booking).raise_for_status().json()
    assert ready(box.dst, accepted).is_success
    assert not progress(box)["picked_at"]
    state[0].protected = frozenset((box.recipient.me["id"], box.author.me["id"]))
    path = f"plugin/{box.key}"
    assert not offer(box.recipient, box.key)
    assert box.dst.post("plugin/control", json={**lease, "busy": False}).status_code == 403
    assert box.src.post("plugin/send", json=task(box.role)).status_code == 403
    assert box.dst.post("plugin/desk", json={"stream": "0" * 16}).status_code == 403
    assert reserve(box.dst, box.key, stage="accepted", version=3).status_code == 403
    assert confirm(box.dst, booking).status_code == 403
    assert ready(box.dst, accepted).status_code == 403
    assert pickup(box.dst, accepted).status_code == 403
    assert box.src.post(f"letters/{box.key}/read").status_code == 403
    deny = {"action": "accept", "version": 2}
    assert box.dst.post(path + "/decide", json=deny).status_code == 403
    role = {"version": 3, "role_version": 1}
    assert box.dst.post(path + "/draft", json=role).status_code == 403
    body = {**role, "answer": "Should not publish", "draft_version": 0}
    assert box.dst.post(path + "/reply", json=body).status_code == 403
    assert not box.recipient.get("letters/" + box.key).json()["picked_at"]


def test_downgraded_service_never_routes_protected_letter_to_ordinary_client(mailbox, lab):
    box = mailbox
    lease = enroll(box.dst, device=True)
    booking = reserve(box.dst, box.key).raise_for_status().json()
    topics(box.recipient)
    feed = box.screen.get("desk", headers={"X-Desk-Feed": "2"}).json()["team"]["feed"]
    with lab.store.connect(write=True) as db:
        db.execute("INSERT INTO isolated_agents VALUES (?)", (box.role["agent_id"],))
        db.execute(
            "INSERT INTO isolated_participants VALUES (?,?)", (box.key, box.recipient.me["id"])
        )
    assert not offer(box.recipient, box.key)
    assert confirm(box.dst, booking).status_code == 404
    assert reserve(box.dst, box.key).status_code == 404
    assert not box.dst.get("plugin/inbox").json()["items"]
    assert box.dst.get(f"plugin/{box.key}/envelope").status_code == 404
    assert (
        box.dst.post("plugin/desk", json={**lease, "stream": feed["stream"]}).json()["items"] == []
    )
    assert box.src.post(f"letters/{box.key}/read").status_code == 409
    assert box.recipient.get(f"letters/{box.key}").json()["state"] == "open"
