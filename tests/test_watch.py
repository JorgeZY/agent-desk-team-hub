"""Personal web progress and route-scoped, content-free completion notifications."""

from handoff_client import draft_proof, read_accepted
from test_agents import CARD, register, session, task
from test_plugin import pair

from hub import db as storage


def watch(actor, cursor=None):
    response = actor.post("plugin/watch", json={"cursor": cursor}).raise_for_status()
    assert response.headers["cache-control"] == "no-store"
    data = response.json()
    assert set(data) == {"active", "cursor", "notices"}
    return data


def send(actor, role):
    return actor.post("plugin/send", json=task(role)).raise_for_status().json()["id"]


def decide(actor, key, action, version):
    body = {"action": action, "version": version}
    if action == "accept":
        item = actor.get(f"plugin/{key}/envelope").raise_for_status().json()
        body["role_version"] = item["role_version"]
    actor.post(f"plugin/{key}/decide", json=body).raise_for_status()


def release(actor, key):
    item = actor.get(f"plugin/{key}/envelope").raise_for_status().json()
    if not item["picked_at"]:
        read_accepted(actor, key, item)
    actor.post(
        f"plugin/{key}/reply",
        json={
            "answer": "PRIVATE-ANSWER",
            "source": "PRIVATE-SOURCE",
            **draft_proof(actor, key, item),
            "draft_version": 0,
        },
    ).raise_for_status()


def test_personal_progress_has_no_titles_search_or_archive(lab, people):
    admin, a, b = people
    sender = session(lab, pair(lab, a)["token"], "a" * 64)
    receiver = session(lab, pair(lab, b)["token"], "b" * 64)
    role = register(receiver)
    key = send(sender, role)
    hidden = (task(role)["topic"], task(role)["question"], "PRIVATE-ANSWER", "PRIVATE-SOURCE")
    assert admin.get("letters/" + key).status_code == 404
    for viewer, total in ((admin, 0), (a, 0), (b, 1)):
        badge = viewer.get("letters/pending-count").raise_for_status()
        assert badge.json() == {"self": viewer.me["id"], "total": total}
        assert key not in badge.text
    assert sender.get("letters/pending-count").status_code == 403
    for viewer, box in ((a, "sent"), (b, "received")):
        assert viewer.get(f"letters?view={box}").json()["items"][0]["id"] == key
        assert viewer.get("letters", params={"q": CARD["name"]}).json()["total"] == 1
    for viewer in (a, b, admin):
        for q in hidden:
            assert viewer.get("letters", params={"q": q, "view": "all"}).json() == {
                "total": 0,
                "more": False,
                "items": [],
            }
    for action in ("accept", "release", "done"):
        for viewer in (a, b):
            for path in ("letters?view=all", "letters/" + key):
                result = viewer.get(path).raise_for_status()
                assert all(text not in result.text for text in hidden)
                assert '"topic"' not in result.text and '"question"' not in result.text
        if action == "accept":
            decide(receiver, key, action, 2)
        elif action == "release":
            release(receiver, key)
        else:
            decide(sender, key, action, 4)
    for viewer in (admin, a, b):
        for box in ("all", "sent", "received", "pending"):
            assert viewer.get("letters?view=" + box).json()["total"] == 0
    assert sender.post(f"letters/{key}/read").json()["answer"] == "PRIVATE-ANSWER"
    assert receiver.get("plugin/inbox?view=progress").json()["items"][0]["state"] == "done"


def test_watch_exact_routes_and_resume(lab, people):
    admin, a, b = people
    ta, tb = pair(lab, a), pair(lab, b, True)
    s = session(lab, ta["token"], "a" * 64)
    r = session(lab, tb["token"], "b" * 64)
    role = register(r)
    blank = {"cursor": "0", "active": False, "notices": {}}
    assert watch(s) == blank
    assert watch(r) == {**blank, "active": True}
    key = send(s, role)
    cursor = key + ".2"
    assert watch(s) == {"cursor": cursor, "notices": {}, "active": True}
    assert watch(r) == {"cursor": cursor, "notices": {"received": 1}, "active": True}
    assert watch(r, cursor)["notices"] == {}
    assert r.get(f"letters/{key}").status_code == 404
    for denied in (
        a,
        b,
        admin,
        lab.client(tb["screen"]),
        lab.client(tb["token"]),
        session(lab, lab.token(b), "b" * 64),
    ):
        assert denied.post("plugin/watch", json={}).status_code in (401, 403)
    for outsider in (
        session(lab, ta["token"], "c" * 64),
        session(lab, tb["token"], "c" * 64),
        session(lab, pair(lab, admin)["token"], "b" * 64),
    ):
        assert watch(outsider, cursor) == blank
        assert outsider.get("plugin/inbox?view=progress").json()["items"] == []
    for invalid in ({"cursor": 1}, {"cursor": "bad"}, {"route": "a" * 64}, {"cursor": key + ".1"}):
        assert r.post("plugin/watch", json=invalid).status_code == 422
    decide(r, key, "accept", 2)
    assert not watch(s, cursor)["notices"] and not watch(r, cursor)["notices"]
    assert r.get("plugin/inbox?view=progress").json()["items"][0]["picked_at"] is None
    assert s.get("plugin/inbox").json()["items"] == []
    progress = s.get("plugin/inbox?view=progress").json()["items"][0]
    assert progress["direction"] == "sent" and progress["state"] == "accepted"
    release(r, key)
    response = watch(s, cursor)
    assert response == {"cursor": key + ".4", "active": False, "notices": {"answered": 1}}
    assert watch(s, response["cursor"])["notices"] == {}
    assert watch(s)["notices"] == {"answered": 1}
    assert watch(r, cursor)["notices"] == {}
    decide(s, key, "done", 4)
    assert watch(r, cursor)["notices"] == {"completed": 1}
    assert not watch(s, cursor)["notices"] and not watch(r)["notices"]
    r.delete("plugin/connection").raise_for_status()
    assert r.post("plugin/watch", json={}).status_code == 401


def test_batch_coalesces_same_second_closures_and_expiration(lab, people):
    _, a, b = people
    s = session(lab, pair(lab, a)["token"], "a" * 64)
    r = session(lab, pair(lab, b)["token"], "b" * 64)
    role = register(r)
    initial = watch(r)["cursor"]
    keys = [send(s, role) for _ in range(9)]
    assert watch(r, initial)["notices"] == {"received": 9}
    decide(r, keys[0], "decline", 2)
    decide(s, keys[1], "cancel", 2)
    with lab.store.connect(write=True) as db:
        db.execute("UPDATE letters SET expires=1 WHERE id=?", (keys[2],))
        storage.expire(db, storage.now())
    final = watch(r, initial)
    assert final["notices"] == {"received": 6, "withdrawn": 1, "incoming_expired": 1}
    assert watch(s, initial)["notices"] == {"declined": 1, "outgoing_expired": 1}
    assert not watch(r, final["cursor"])["notices"]
    assert watch(r)["notices"] == {"received": 6}
    assert r.get("plugin/inbox?view=progress").json()["more"] is False
    assert task(role)["topic"] not in r.get("plugin/inbox?view=progress").text
    for key in keys:
        assert "topic" not in r.get(f"plugin/{key}/envelope").json()
    assert b.get("letters?view=all&limit=2&offset=4").json()["total"] == 6
    assert a.get("letters?view=sent&limit=2&offset=4").json()["more"] is False
