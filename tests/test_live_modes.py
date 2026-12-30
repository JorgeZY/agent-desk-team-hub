"""Single, unmodified Hub process and fresh accounts. No fixed profile fixture."""

import secrets
import sqlite3
import uuid
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier

import pytest
from conftest import action, question
from handoff_client import confirm, enroll, poll, reserve
from test_agents import register, session, task
from test_guardrails import before, denied, run_hook, submit
from test_handoff import click, offer
from test_isolation_server import Reviewer, approve_review, uid
from test_native_plugin import NODE, Desk
from test_plugin import pair
from test_town import display

from hub import db as storage
from hub import manage
from hub.db import digest


def mode(human):
    return human.get("security/mode").raise_for_status().json()


def choice(info, target):
    return {
        "mode": target,
        "member": info["member"],
        "revision": info["revision"],
        "team_revision": info["team_revision"],
    }


def select(human, target):
    return human.put("security/mode", json=choice(mode(human), target)).raise_for_status().json()


def member_policy(admin, human, forced):
    info = mode(human)
    data = {"forced": forced, "revision": info["revision"], "team_revision": info["team_revision"]}
    return admin.put("security/policies/" + info["member"], json=data)


def team_policy(admin, forced):
    data = {"forced": forced, "revision": mode(admin)["team_revision"]}
    return admin.put("security/policies", json=data).raise_for_status().json()


def plug(lab, human):
    grant, proof = pair(lab, human), secrets.token_hex(32)
    return grant, proof, session(lab, grant["token"], proof)


def refresh(client, expected):
    policy = client.get("plugin/mode").raise_for_status().json()
    assert set(policy) == {"member", "connection", "isolated", "epoch", "protocol"}
    assert policy["protocol"] == "2"
    assert policy["isolated"] == expected
    client.headers["X-Desk-Mode"] = str(policy["epoch"])
    return policy


def bind(sender, role, key, frozen=None):
    return dict(
        letter=key,
        agent=role["agent_id"],
        active=role["version"],
        frozen=frozen or role["version"],
        peer=sender.me["id"],
        instance=uid(),
        job=uid(),
        stop=digest(uid()),
    )


def test_personal_and_manager_choices_are_browser_only_and_compare_versions(lab, people):
    admin, alice, bob = people
    initial = mode(alice)
    assert initial["mode"] == "ordinary" and not initial["forced"] and initial["mixed"]
    body = choice(initial, "isolated")
    for c in [plug(lab, admin)[2], lab.client(lab.token(admin))]:
        assert c.get("security/mode").status_code == 403
        assert c.get("security/policies").status_code == 403
        assert c.put("security/mode", json=body).status_code == 403
        assert c.put("security/policies", json={"forced": True, "revision": 1}).status_code == 403
    assert alice.get("security/policies").status_code == 403
    assert member_policy(alice, bob, True).status_code == 403
    assert alice.put("security/mode", json={**body, "forced": False}).status_code == 422
    assert bob.put("security/mode", json=body).status_code == 409
    with ThreadPoolExecutor(2) as workers:
        edits = [workers.submit(alice.put, "security/mode", json=body) for _ in range(2)]
        assert sorted(e.result().status_code for e in edits) == [200, 409]
    info = mode(alice)
    assert info["epoch"] == 1 and info["mode"] == "isolated"
    assert select(alice, "isolated")["epoch"] == 1
    assert mode(bob) == {**initial, "member": bob.me["id"]}
    forced = member_policy(admin, bob, True).raise_for_status().json()
    assert forced["member_forced"] and forced["mode"] == "isolated"
    assert forced["preference"] == "ordinary"
    assert bob.put("security/mode", json=choice(forced, "ordinary")).status_code == 403
    stale = choice(info, "ordinary")
    roster = team_policy(admin, True)
    assert len(roster["members"]) == 3 and all(m["team_forced"] for m in roster["members"])
    assert admin.get("me").json()["mode_forced"]
    assert alice.put("security/mode", json=stale).status_code == 409
    invite = admin.post("invites", json={"count": 1}).json()[0]
    new = lab.join(invite["code"], "mira")
    assert new.me["isolated"] and new.me["mode_forced"]
    assert admin.put("security/policies", json={"forced": False, "revision": 1}).status_code == 409
    team_policy(admin, False)
    assert mode(new)["mode"] == "ordinary" and mode(admin)["mode"] == "ordinary"
    assert mode(alice)["mode"] == mode(bob)["mode"] == "isolated"
    assert mode(alice)["epoch"] == 1 and not mode(alice)["forced"]
    assert mode(bob)["member_forced"]
    assert member_policy(admin, bob, False).json()["mode"] == "ordinary"
    assert alice.put("security/mode", json=stale).status_code == 409


def test_team_policy_and_personal_choice_race_preserves_the_committed_preference(people):
    admin, alice, _ = people
    initial = mode(alice)
    intent = choice(initial, "isolated")
    barrier = Barrier(2)

    def personal():
        barrier.wait(timeout=5)
        return alice.put("security/mode", json=intent)

    with ThreadPoolExecutor(1) as thread:
        edit = thread.submit(personal)
        barrier.wait(timeout=5)
        admin.put(
            "security/policies", json={"forced": True, "revision": initial["team_revision"]}
        ).raise_for_status()
        response = edit.result()
    assert response.status_code in (200, 409)
    active = mode(alice)
    assert active["team_forced"] and active["mode"] == "isolated"
    assert active["epoch"] == initial["epoch"] + 1
    team_policy(admin, False)
    assert mode(alice)["mode"] == ("isolated" if response.is_success else "ordinary")
    assert alice.put("security/mode", json=intent).status_code == 409


def test_force_covers_every_connection_without_reassigning_project_mail(lab, people):
    admin, alice, bob = people
    devices = [plug(lab, bob), plug(lab, bob)]
    origin = plug(lab, alice)[2]
    keys = []
    for index, (_, _, client) in enumerate(devices):
        role = register(client, name=f"资料问答{index}")
        keys.append(origin.post("plugin/send", json=task(role)).raise_for_status().json()["id"])
    team_policy(admin, True)
    readers = []
    query = {"view": "progress", "offset": 0}
    for (grant, proof, client), key in zip(devices, keys, strict=True):
        assert client.get("plugin/inbox").status_code == 403
        review = Reviewer(lab, bob, grant, proof)
        assert [v["id"] for v in review.act("view", query)["items"]] == [key]
        readers.append((review, review.sign("view", query)))
    team_policy(admin, False)
    for grant, _, client in devices:
        assert client.get("plugin/inbox").status_code == 409
        assert refresh(client, False)["connection"] == grant["connection"]
        assert not client.get("plugin/inbox").raise_for_status().json()["items"]
    team_policy(admin, True)
    for review, stale in readers:
        refresh(review.api, True)
        assert review.post(stale).status_code in (403, 409)
        review.authorize()
        assert len(review.act("view", query)["items"]) == 1


def test_one_connection_one_role_two_directions_and_two_mode_changes(lab, people):
    _, alice, bob = people
    _, _, src = plug(lab, alice)
    grant, proof, raw = plug(lab, bob)
    a = register(src, name="公开资料")
    old = register(raw)
    archive = bob.get("plugin/marketplace.zip").raise_for_status().content
    assert select(bob, "isolated")["epoch"] == 1
    assert archive == bob.get("plugin/marketplace.zip").raise_for_status().content
    assert raw.get("plugin/inbox").status_code == 403
    assert src.post("plugin/send", json=task(old)).status_code == 409
    review = Reviewer(lab, bob, grant, proof)
    (role,) = review.act("view", {"view": "mine"})["agents"]
    assert role["agent_id"] == old["agent_id"] and role["here"] and role["isolated"]
    assert role["version"] == 2
    assert src.get("agents").json()["agents"][-1]["isolated"]
    assert any(
        c["agent_id"] == a["agent_id"] and not c["isolated"]
        for c in review.act("view", {"view": "directory"})["agents"]
    )
    # Ordinary -> isolated -> ordinary. The primary session gets no access to this mailbox.
    key = src.post("plugin/send", json=task(role)).raise_for_status().json()["id"]
    binding = bind(alice, role, key)
    assert review.act("start", {"version": 2}, **binding)["question"] == "ABCD-secret"
    assert "ABCD-secret" not in bob.get("letters/" + key).text
    reply = {"version": 3, "answer": "已核对订单范围", "draft_version": 0}
    review.act("reply", reply, **binding)
    assert src.post(f"letters/{key}/read").json()["answer"] == reply["answer"]
    # Isolated -> ordinary -> isolated, including the normal two-phase handoff.
    another = review.send(a, question="本次发布范围")
    assert src.get(f"plugin/{another}/envelope").json()["peer_isolated"]
    booking = reserve(src, another).raise_for_status().json()
    job = confirm(src, booking).raise_for_status().json()
    proof_read = {k: job[k] for k in ("operation", "pickup")}
    assert src.post(f"letters/{another}/read", json=proof_read).json()["question"] == "本次发布范围"
    current = {"version": 3, "role_version": a["version"]}
    draft = src.post(f"plugin/{another}/draft", json=current).raise_for_status().json()
    answer = {**reply, **current, **draft}
    assert (
        src.post(f"plugin/{another}/reply", json=answer).raise_for_status().json()["state"]
        == "replied"
    )
    read = {**bind(alice, a, another), "active": None}
    assert review.act("read", {"version": 4}, **read)["answer"] == reply["answer"]
    stale = review.sign("view", {"view": "mine"})
    assert select(bob, "ordinary")["epoch"] == 2
    assert raw.get("agents").status_code == 409
    assert refresh(raw, False)["connection"] == grant["connection"]
    (current,) = raw.get("agents?mine=true").json()["agents"]
    assert current["agent_id"] == old["agent_id"] and current["here"] and not current["isolated"]
    assert raw.get(f"plugin/{another}/envelope").status_code == 404
    assert raw.post(f"letters/{another}/read").status_code == 404
    assert raw.post(f"letters/{key}/read").status_code == 404
    assert bob.get(f"letters/{another}").json()["delivery_hold"] == "isolation_required"
    assert alice.get(f"letters/{another}").json()["delivery_hold"] == "peer_suspended"
    assert src.post("plugin/send", json=task(role)).status_code == 409
    fresh = src.post("plugin/send", json=task(current)).raise_for_status().json()
    assert raw.get(f"plugin/{fresh['id']}/envelope").is_success
    assert select(bob, "isolated")["epoch"] == 3
    assert review.post(stale).status_code == 409
    refresh(review.api, True)
    assert review.post(stale).status_code in (403, 409)
    review.authorize()
    assert review.act("read", {"version": 4}, **read)["answer"] == reply["answer"]


@pytest.mark.parametrize("actor", ["owner", "peer"])
def test_switch_retires_handoff_and_protects_unfinished_mail(lab, people, actor):
    admin, alice, bob = people
    a, first, src = plug(lab, alice)
    b, second, dst = plug(lab, bob)
    before = register(dst)
    key = src.post("plugin/send", json=task(before)).json()["id"]
    lease = enroll(dst)
    button = offer(bob, key)
    click(bob, key, button).raise_for_status()
    reserved = poll(dst, lease)
    who, client = (bob, dst) if actor == "owner" else (alice, src)
    assert mode(who)["pending"] == 1
    member_policy(admin, who, True).raise_for_status()
    assert not confirm(dst, reserved).is_success
    assert not click(bob, key, button).is_success
    assert not client.get("plugin/inbox").is_success
    assert bob.get("letters/" + key).json()["state"] == "open"
    member_policy(admin, who, False).raise_for_status()
    assert refresh(client, False)["epoch"] == 2
    assert client.get(f"plugin/{key}/envelope").status_code == 404
    assert not offer(bob, key)
    assert not click(bob, key, button).is_success
    assert not confirm(dst, reserved).is_success
    assert not reserve(dst, key).is_success
    assert "isolation_required" in who.get("letters").text
    select(who, "isolated")
    if actor == "owner":
        review = Reviewer(lab, bob, b, second)
        (current,) = review.act("view", {"view": "mine"})["agents"]
        binding = bind(alice, current, key, frozen=before["version"])
        assert review.act("start", {"version": 2}, **binding)["question"] == "ABCD-secret"
    else:
        review = Reviewer(lab, alice, a, first)
        assert review.act("view", {"view": "envelope"}, letter=key)["state"] == "open"
        assert offer(bob, key)


def test_personal_mode_revokes_screen_details_until_a_new_opt_in(lab, people):
    _, alice, bob = people
    device, old, toggle = display(lab, bob)
    sender = plug(lab, alice)[2]
    role = register(old)
    sender.post("plugin/send", json=task(role)).raise_for_status()
    assert device.get("desk").json()["team"]["feed"]["in"]
    select(bob, "isolated")
    assert "feed" not in device.get("desk").json()["team"]
    assert bob.get("isolation/transition").json()["screens"] == 0
    assert bob.put(toggle, json={"enabled": True}).status_code == 403
    select(bob, "ordinary")
    assert "feed" not in device.get("desk").json()["team"]
    assert bob.put(toggle, json={"enabled": True}).is_success
    assert not device.get("desk").json()["team"]["feed"]["in"]


def test_suspended_sender_is_visible_but_not_actionable_until_their_return(lab, people):
    _, alice, bob = people
    screen, dst, _ = display(lab, bob)
    role = register(dst)
    grant, proof, _ = plug(lab, alice)
    select(alice, "isolated")
    review = Reviewer(lab, alice, grant, proof)
    key = review.send(role)
    lease = enroll(dst, device=True)
    feed = screen.get("desk").json()["team"]["feed"]
    view = {**lease, "stream": feed["stream"]}

    def controls():
        return dst.post("plugin/desk", json=view).raise_for_status().json()["items"]

    assert controls()[0]["key"] == feed["in"][0]["key"]
    select(alice, "ordinary")
    assert not controls()
    assert not screen.get("desk").json()["team"]["feed"]["in"]
    assert not reserve(dst, key, **view).is_success
    assert dst.get("plugin/inbox").json()["items"][0]["delivery_hold"] == "peer_suspended"
    paused = dst.get(f"plugin/{key}/envelope").raise_for_status().json()
    assert paused["delivery_hold"] == "peer_suspended" and paused["allowed"] == ["decline"]
    assert not offer(bob, key)
    select(alice, "isolated")
    assert controls()[0]["key"] == feed["in"][0]["key"]
    assert offer(bob, key)
    assert "delivery_hold" not in dst.get(f"plugin/{key}/envelope").json()
    assert reserve(dst, key, **view).is_success


def test_unclaimed_pairing_and_reviewer_codes_do_not_survive_policy_changes(lab, people):
    admin, alice, _ = people
    _, _, plug_api = plug(lab, alice)
    waiting = lab.client()
    login = waiting.post("pair/start").raise_for_status().json()
    data = {"code": login["code"], "with_desk": True, "with_topics": True}
    alice.post("pair/approve", json=data).raise_for_status()
    member_policy(admin, alice, True).raise_for_status()
    assert waiting.post("pair/claim", json={"claim": login["claim"]}).status_code == 404
    refresh(plug_api, True)
    invitation = plug_api.post("isolation/request").raise_for_status().json()
    approve_review(alice, invitation["code"])
    pending = plug_api.post("isolation/request").raise_for_status().json()
    member_policy(admin, alice, False).raise_for_status()
    member_policy(admin, alice, True).raise_for_status()
    assert refresh(plug_api, True)["epoch"] == 3
    assert alice.post("isolation/inspect", json={"code": pending["code"]}).status_code == 403
    old = plug_api.post("isolation/authorize", json={"claim": invitation["claim"]})
    assert old.status_code == 403


def test_legacy_mail_cannot_publish_around_a_forced_reviewer(lab, people):
    admin, alice, bob = people
    draft = alice.post("letters", json=question(bob)).raise_for_status().json()
    sent = action(alice, alice.post("letters", json=question(bob)).json(), "publish")
    accepted = action(bob, sent, "accept")
    legacy = lab.client(lab.token(bob))
    member_policy(admin, bob, True).raise_for_status()
    assert legacy.get("letters").status_code == 403
    assert bob.post("letters", json=question(alice)).status_code == 409
    assert alice.post("letters", json=question(bob)).status_code == 409
    action(alice, draft, "publish", expected=409)
    reply = {"answer": "仅作验证", "version": accepted["version"], "draft_version": 0}
    assert bob.put(f"letters/{sent['id']}/reply", json=reply).status_code == 409
    assert action(alice, accepted, "cancel")["state"] == "cancelled"


@pytest.mark.skipif(not NODE, reason="Node.js required")
def test_isolated_diagnostics_and_unpairing_are_local_status_only(
    lab, people, tmp_path, monkeypatch
):
    monkeypatch.setenv("AGENT_DESK_SESSION", "off")
    # The test Hub has no Bridge endpoint. Never probe an installed Bridge.
    monkeypatch.setenv("AGENT_DESK_PORT", lab.url.rsplit(":", 1)[1])
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cli"))
    _, alice, _ = people
    desk = Desk(tmp_path, "local")
    desk.pair(lab, alice)
    select(alice, "isolated")
    for name in ("device", "disconnect"):
        result = run_hook(
            desk,
            "entry",
            "UserPromptSubmit",
            prompt_id=str(uuid.uuid4()),
            prompt=f"/hub:{name} NEVER_ECHO",
        )
        assert result["suppressOriginalPrompt"]
        turn = str(uuid.uuid4())
        submit(desk, turn, "/hub:" + name)
        status = desk.command(name, prompt_id=turn)
        if name == "device":
            assert status["bridge"] is False
        else:
            assert status["revoked"]
        denied(before(desk, turn, "Bash"))
        ordinary = str(uuid.uuid4())
        submit(desk, ordinary, "本地开发")
        assert not before(desk, ordinary, "Read")


@pytest.mark.skipif(not NODE, reason="Node.js required")
def test_real_ordinary_preview_cannot_survive_either_mode_round_trip(
    lab, people, tmp_path, monkeypatch
):
    monkeypatch.setenv("AGENT_DESK_SESSION", "off")
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(tmp_path / "cli"))
    _, alice, bob = people
    desk = Desk(tmp_path, "sender")
    config = desk.pair(lab, alice)
    card = register(plug(lab, bob)[2])

    def prepare():
        (role,) = desk.command("find", card["agent_id"])["agents"]
        return desk.run(
            "delegate",
            agent_id=role["agent_id"],
            agent_version=role["version"],
            topic="发布计划",
            question="本周可以公开哪些内容？",
        )

    first = prepare()
    assert "普通会话" in first["description"]["to"]["delivery"]
    select(alice, "isolated")
    select(alice, "ordinary")
    assert "error" in desk.confirm(first)
    second = prepare()
    select(bob, "isolated")
    assert "error" in desk.confirm(second)
    assert bob.get("letters").json()["total"] == 0
    approved = prepare()
    assert approved["description"]["to"]["delivery"] == "独立审核"
    assert desk.confirm(approved)["letter"]["state"] == "open"
    assert (
        lab.client(config["token"]).get("plugin/mode").json()["connection"] == config["connection"]
    )


def test_peer_mode_changes_invalidate_ordinary_and_reviewed_draft_permits(lab, people):
    _, alice, bob = people
    _, _, src = plug(lab, alice)
    grant, proof, dst = plug(lab, bob)
    role = register(dst)
    key = src.post("plugin/send", json=task(role)).json()["id"]
    accepted = confirm(dst, reserve(dst, key).raise_for_status().json()).raise_for_status().json()
    pickup = {k: accepted[k] for k in ("operation", "pickup")}
    dst.post(f"letters/{key}/read", json=pickup).raise_for_status()
    fields = {"version": 3, "role_version": 1}
    permit = dst.post(f"plugin/{key}/draft", json=fields).raise_for_status().json()
    select(alice, "isolated")
    reply = {"answer": "请核对当前接收方", "version": 3, "draft_version": 0}
    answer = {**fields, **permit, **reply}
    assert dst.post(f"plugin/{key}/reply", json=answer).status_code == 409
    select(bob, "isolated")
    review = Reviewer(lab, bob, grant, proof)
    (current,) = review.act("view", {"view": "mine"})["agents"]
    binding = bind(alice, current, key, frozen=1)
    review.act("draft", {"version": 3}, **binding)
    old = review.sign("reply", reply, **binding)
    select(alice, "ordinary")
    select(alice, "isolated")
    assert review.post(old).status_code == 409
    assert bob.get("letters/" + key).json()["state"] == "accepted"
    binding["job"] = uid()
    review.act("draft", {"version": 3}, **binding)
    assert review.act("reply", reply, **binding)["state"] == "replied"


def test_v6_protected_role_and_policy_survive_reopen(lab, people, tmp_path):
    admin, alice, bob = people
    _, proof, client = plug(lab, alice)
    previous = register(client)
    sender = plug(lab, bob)[2]
    key = sender.post("plugin/send", json=task(previous)).raise_for_status().json()["id"]
    select(alice, "isolated")
    Reviewer(lab, alice).act(
        "create",
        {
            "name": "独立审核",
            "mission": "回复公开资料",
            "skills": ["资料"],
        },
    )
    old = storage.Store(tmp_path / "v6")
    old.folder.mkdir()
    with sqlite3.connect(old.path) as dst, lab.store.connect() as src:
        src.backup(dst)
        dst.executescript("DROP TABLE member_modes; DROP TABLE team_mode; PRAGMA user_version=6;")
        # v6 stored separate labels per role and letter. Reproduce a member
        # who used the ordinary plugin before enrolling in the isolated trial.
        dst.execute("DELETE FROM isolated_agents WHERE agent=?", (previous["agent_id"],))
        dst.execute("DELETE FROM isolated_participants WHERE letter=?", (key,))
        dst.execute("UPDATE agents SET version=1 WHERE id=?", (previous["agent_id"],))
    old.initialize()
    with old.connect() as db:
        assert tuple(db.execute("SELECT member,isolated FROM member_modes").fetchone()) == (
            alice.me["id"],
            1,
        )
        assert db.execute("SELECT count(*) FROM isolated_agents").fetchone()[0] == 2
        assert tuple(
            db.execute(
                "SELECT version,binding FROM agents WHERE id=?", (previous["agent_id"],)
            ).fetchone()
        ) == (2, digest(proof))
        assert tuple(db.execute("SELECT letter,member FROM isolated_participants").fetchone()) == (
            key,
            alice.me["id"],
        )
    member_policy(admin, bob, True).raise_for_status()
    team_policy(admin, True)
    reopened = storage.Store(tmp_path / "restored")
    with manage.backup(lab.store).open("rb") as stream:
        manage.restore(reopened, stream)
    reopened.initialize()
    with reopened.connect() as db:
        assert not db.execute("SELECT 1 FROM credentials").fetchone()
        assert db.execute("SELECT forced FROM team_mode").fetchone()[0]
        assert db.execute(
            "SELECT forced FROM member_modes WHERE member=?", (bob.me["id"],)
        ).fetchone()[0]
        assert db.execute(
            "SELECT isolated FROM member_modes WHERE member=?", (alice.me["id"],)
        ).fetchone()[0]
