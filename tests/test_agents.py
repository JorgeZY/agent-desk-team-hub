"""Real HTTP tests for private routes, approvals, offline queues and v1 upgrades."""

import json
import secrets
import sqlite3

import pytest
from conftest import action, question

from hub import db, manage

CARD = {
    "name": "订单小獭",
    "mission": "解释订单接口和分页契约，只给脱敏示例。",
    "skills": ["订单", "分页"],
    "project": "交易 A",
    "avatar": "mint",
}


def session(lab, token, tag):
    client = lab.client(token)
    client.headers["X-Desk-Session"] = tag
    return client


def register(client, **overrides):
    response = client.post("agents", json={**CARD, **overrides})
    assert response.status_code == 201, response.text
    return response.json()


def task(card):
    return {
        "client_id": secrets.token_hex(10),
        "agent_id": card["agent_id"],
        "topic": "私有分页问题",
        "agent_version": card["version"],
        "question": "ABCD-secret",
    }


def test_two_projects_two_sides_and_no_content_leaks(lab, people):
    admin, a, b = people
    ta, tb = lab.token(a), lab.token(b)
    tag = secrets.token_hex(32)
    source = session(lab, ta, "a" * 64)
    other_source = session(lab, ta, "b" * 64)
    one = session(lab, tb, tag)
    two = session(lab, tb, "c" * 64)
    unbound = lab.client(tb)
    card = register(one)
    assert register(one)["agent_id"] == card["agent_id"]
    assert two.post("agents", json=CARD).status_code == 409
    other = register(two, name="路演员", project="市场 B", skills=["客户"], mission="确认演示范围")
    same = register(one, name="回归助手")
    local = one.get("agents?mine=true").json()["agents"]
    assert {x["agent_id"] for x in local if x["here"]} == {same["agent_id"], card["agent_id"]}
    assert not next(x for x in local if x["agent_id"] == other["agent_id"])["here"]
    public = source.get("agents", params={"q": "分页契约"})
    assert len(public.json()["agents"]) == 2
    assert tag not in public.text and db.digest(tag) not in public.text
    assert all(s not in public.text for s in ("binding", "lease", "credential", "session_id", tb))
    for p in (admin, b, unbound):
        assert p.post("agents", json=CARD).status_code == 403
    assert one.post("agents", json={**CARD, "session_id": "x"}).status_code == 422
    assert one.post("agents", json={**CARD, "project": "/home/private"}).status_code == 422
    assert one.post("agents", json={**CARD, "avatar": "0" * 256}).status_code == 422
    assert (
        source.post("letters", json={**task(card), "recipient": admin.me["id"]}).status_code == 422
    )
    data = task(card)
    draft = source.post("letters", json=data).json()
    assert draft["recipient"] == b.me["id"]
    path = "letters/" + draft["id"]
    assert source.post("letters", json=data).json() == draft
    assert other_source.post("letters", json=data).status_code == 404
    assert b.get(path).status_code == 404
    assert (
        a.put(
            path, json={**{k: v for k, v in question(b).items() if k != "client_id"}, "version": 1}
        ).status_code
        == 409
    )
    sent = action(a, draft, "publish")
    assert one.get(path).status_code == 404
    assert one.post("agents/pulse").json() == {"bound": 2, "pending": 0}
    accepted = action(b, sent, "accept")
    assert one.post("agents/pulse").json()["pending"] == 1
    assert two.post("agents/pulse").json()["pending"] == 0
    assert one.get("letters?view=assigned").json()["items"][0]["agent_name"] == card["name"]
    assert one.get(path).json()["mission"] == card["mission"]
    assert b.get(path).json()["picked_at"] is None
    assert b.post(path + "/read").status_code == 403
    assert two.post(path + "/read").status_code == 404
    assert source.post(path + "/read").json()["picked_at"] is None
    receipt = one.post(path + "/read").json()
    assert receipt["picked_at"] >= accepted["accepted"]
    assert source.get(path).json()["picked_at"] == receipt["picked_at"]
    assert one.post(path + "/read").json() == receipt
    assert receipt["version"] == accepted["version"]
    frame = b.get("desk")
    assert frame.json()["team"]["slots"][0]["agent"] == card["name"]
    assert len(frame.content) <= 2048
    assert all(
        v not in frame.text
        for v in (tag, card["mission"], card["project"], data["question"], card["agent_id"])
    )
    reply = {"version": accepted["version"], "draft_version": 0, "answer": "草稿"}
    for denied in (
        unbound,
        two,
        admin,
        other_source,
        lab.client(ta),
        session(lab, lab.token(admin), tag),
    ):
        assert denied.get(path).status_code == 404
        assert denied.get("letters", params={"q": "分页"}).json()["total"] == 0
        assert denied.put(path + "/reply", json=reply).status_code == 404
    assert one.put(path + "/reply", json=reply).status_code == 200
    assert one.get("letters?view=assigned").json()["total"] == 0
    assert one.get("letters").json()["total"] == 1
    assert source.get(path).json()["answer"] is None
    released = action(b, accepted, "release", draft_version=1)
    assert source.post("agents/pulse").json()["pending"] == 1
    assert source.get("letters?view=assigned").json()["items"][0]["state"] == "replied"
    assert other_source.get(path).status_code == 404
    assert source.get(path).json()["answer"] == "草稿"
    assert not any(s in json.dumps(released) for s in (tag, tb, "binding", "origin"))
    action(a, released, "done")
    assert source.post("agents/pulse").json()["pending"] == 0


def test_edit_pause_stale_draft_revoke_and_reconnect(lab, people):
    admin, a, b = people
    tag = secrets.token_hex(32)
    one = session(lab, lab.token(b), tag)
    card = register(one)
    path = "agents/" + card["agent_id"]
    draft = a.post("letters", json=task(card)).json()
    edit = {**CARD, "name": "订单观察员", "paused": True, "version": 1}
    for actor in (a, admin, session(lab, lab.token(b), "1" * 64)):
        assert actor.put(path, json=edit).status_code == 404
    paused = one.put(path, json=edit).json()
    assert paused["version"] == 2
    assert a.get("agents").json()["agents"] == []
    assert b.get("agents").json()["agents"][0]["paused"]
    assert a.post("letters", json=task(paused)).status_code == 409
    assert one.put(path, json=edit).status_code == 409
    action(a, draft, "publish", 409)
    latest = b.put(path, json={**edit, "paused": False, "version": 2}).json()
    assert a.post("letters", json=task(card)).status_code == 409
    action(a, draft, "publish", 409)
    update = task(latest)
    del update["client_id"]
    fresh = a.put("letters/" + draft["id"], json={**update, "version": draft["version"]}).json()
    assert fresh["agent_name"] == edit["name"]
    with lab.store.connect(write=True) as conn:
        conn.execute("UPDATE agents SET seen=?", (db.now() - 50,))
    lab.store.tick()
    assert "online" not in a.get("agents").json()["agents"][0]
    assert not lab.client(lab.token(a)).get("agents").json()["agents"][0]["online"]
    sent = action(a, fresh, "publish")
    accepted = action(b, sent, "accept")
    assert one.post("agents/pulse").json()["pending"] == 1
    assert lab.client(lab.token(a)).get("agents").json()["agents"][0]["online"]
    for token in b.get("tokens").json():
        assert b.delete("tokens/" + token["id"]).is_success
    assert one.post("agents/pulse").status_code == 401
    assert "online" not in a.get("agents").json()["agents"][0]
    assert not lab.client(lab.token(a)).get("agents").json()["agents"][0]["online"]
    restored = session(lab, lab.token(b), tag)
    assert restored.get("letters?view=assigned").json()["items"][0]["id"] == sent["id"]
    action(a, accepted, "cancel")
    assert restored.get("letters/" + draft["id"]).status_code == 404
    assert restored.post("agents/pulse").json()["pending"] == 0


def test_deadline_and_owner_disable_never_retarget(lab, people):
    admin, a, b = people
    token = lab.token(b)
    original = session(lab, token, secrets.token_hex(32))
    alternate = session(lab, token, secrets.token_hex(32))
    card = register(original)
    register(alternate, name="候补")
    draft = a.post("letters", json=task(card)).json()
    action(b, action(a, draft, "publish"), "accept")
    path = "letters/" + draft["id"]
    with lab.store.connect(write=True) as conn:
        conn.execute("UPDATE letters SET expires=? WHERE id=?", (db.now() - 1, draft["id"]))
    assert original.get(path).status_code == 404
    assert original.get("letters?view=assigned").json()["total"] == 0
    assert original.post("agents/pulse").json()["pending"] == 0
    assert original.post(path + "/read").status_code == 404
    assert a.get(path).json()["state"] == "expired"
    again = a.post("letters", json=task(card)).json()
    sent = action(a, again, "publish")
    action(b, sent, "accept")
    assert admin.post("members/" + b.me["id"] + "/disable").is_success
    assert not a.get("agents").json()["agents"]
    assert original.get("letters").status_code == alternate.get("letters").status_code == 401
    assert a.get("letters/" + sent["id"]).json()["state"] == "cancelled"


def test_existing_mail_upgrade_backup_and_rollback(tmp_path, lab, people):
    _, a, b = people
    data = question(b)
    draft = a.post("letters", json=data).json()
    saved = manage.backup(lab.store)
    # Strip only the additive tables in a disposable copy to construct a v1 volume.
    with sqlite3.connect(saved) as old:
        old.executescript(
            "DROP TABLE letter_portraits; DROP TABLE letter_routes; DROP TABLE agents; PRAGMA user_version=1;"
        )
    old.close()
    upgraded = db.Store(tmp_path / "new")
    with saved.open("rb") as stream:
        manage.restore(upgraded, stream)
    upgraded.initialize()
    upgraded.initialize()
    with upgraded.connect() as copy:
        assert copy.execute("PRAGMA user_version").fetchone()[0] == 8
        assert copy.execute("SELECT count(*) FROM credentials").fetchone()[0] == 0
        assert copy.execute("SELECT id FROM letters").fetchone()[0] == draft["id"]
        assert copy.execute("SELECT count(*) FROM agents").fetchone()[0] == 0
        assert not copy.execute("PRAGMA foreign_key_check").fetchall()
    rollback = db.Store(tmp_path / "rollback")
    with saved.open("rb") as stream:
        manage.restore(rollback, stream)
    with rollback.connect(write=True) as copy:
        assert copy.execute("PRAGMA user_version").fetchone()[0] == 1
        assert copy.execute("SELECT question FROM letters").fetchone()[0] == data["question"]
        copy.execute("PRAGMA user_version=999")
    with pytest.raises(RuntimeError):
        rollback.initialize()
