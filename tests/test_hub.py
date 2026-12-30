import json
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing

import httpx
import pytest
from conftest import PASSWORD, action, question
from websockets.exceptions import ConnectionClosed, InvalidStatus
from websockets.sync.client import connect

from hub.db import Store, now
from hub.manage import backup, restore
from hub.transport import clean_origin


def test_install_join_login_and_backup(lab):
    setup = lab.store.bootstrap.read_text()
    client = lab.client()
    assert client.get("setup").json() == {"first": True, "me": None}
    assert client.get("members").status_code == 401
    for path in ("/data/first-run.txt", "/assets/../schema.sql", "/first-run.txt", "/hub.sqlite3"):
        assert httpx.get(lab.url + path, trust_env=False).status_code == 404
    owner = lab.join(setup)
    assert not lab.store.bootstrap.exists()
    assert owner.me["admin"]
    assert "password" not in owner.me
    assert owner.get("setup").json()["first"] is False
    code = owner.post("invites", json={}).json()[0]["code"]
    person = lab.join(code, "sales")
    assert not person.me["admin"]
    data = {
        "code": code,
        "handle": "guest",
        "password": PASSWORD,
        "name": "guest",
        "agent": "xy",
        "avatar": "snow",
        "role": "销售",
    }
    for stale in (setup, code):
        assert client.post("join", json={**data, "code": stale}).status_code == 403
    assert person.post("invites", json={}).status_code == 403
    assert person.post("logout").is_success
    assert person.get("me").status_code == 401
    login = person.post("login", json={"handle": "SALES", "password": PASSWORD})
    assert login.status_code == 200
    assert "HttpOnly" in login.headers["set-cookie"]
    assert "samesite=strict" in login.headers["set-cookie"].lower()
    assert PASSWORD not in login.text
    # Backup while the app is live, then open the result using the same initialization as a restart.
    copy = backup(lab.store)
    with closing(sqlite3.connect(copy)) as db:
        assert db.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        assert db.execute("SELECT count(*) FROM members").fetchone()[0] == 2
        assert (
            db.execute("SELECT password FROM members LIMIT 1")
            .fetchone()[0]
            .startswith("$argon2id$")
        )
    restored = Store(copy.parent / "restored")
    with copy.open("rb") as stream:
        restore(restored, stream)
    restored.initialize()
    assert not restored.bootstrap.exists()
    assert PASSWORD.encode() not in restored.path.read_bytes()
    assert code.encode() not in restored.path.read_bytes()
    with restored.connect() as db:
        assert db.execute("SELECT count(*) FROM credentials").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM invites").fetchone()[0] == 0
    with copy.open("rb") as stream, pytest.raises(SystemExit, match="empty data volume"):
        restore(restored, stream)


def test_auth_and_origins(lab):
    url = lab.url + "/api/v1/login"
    with httpx.Client(trust_env=False) as c:
        assert c.post(url, json={}).status_code == 403
        headers = {"X-Desk": "1"}
        assert (
            c.post(url, headers={**headers, "Origin": "https://other.test"}, json={}).status_code
            == 403
        )
        assert c.post(url, headers=headers, content="text").status_code == 415
        assert c.post(url, headers=headers, content=b"x" * 32769).status_code == 413
        r = c.post(url, headers=headers, json={"handle": "bad", "password": "secret"})
        assert r.status_code == 422 and "secret" not in r.text
        assert c.get(lab.url).headers["x-frame-options"] == "DENY"
        for _ in range(30):
            r = c.post(url, headers=headers, json={"handle": "unknown", "password": PASSWORD})
        assert r.status_code == 401
        assert (
            c.post(
                url, headers=headers, json={"handle": "unknown", "password": PASSWORD}
            ).status_code
            == 429
        )
    assert clean_origin("https://hub.example/") == "https://hub.example"
    with pytest.raises(ValueError):
        clean_origin("https://hub.example/unexpected")


def test_invites_and_disabling(lab, people):
    owner, a, b = people
    item = owner.post("invites", json={}).json()[0]
    assert item["code"] not in owner.get("invites").text
    assert a.delete("invites/" + item["id"]).status_code == 403
    assert owner.delete("invites/" + item["id"]).is_success
    assert not owner.get("invites").json()
    token = lab.client(lab.token(b))
    assert owner.post("members/" + owner.me["id"] + "/disable").status_code == 403
    draft = a.post("letters", json=question(b)).json()
    opened = action(a, draft, "publish")
    assert b.post("members/" + a.me["id"] + "/disable").status_code == 403
    assert owner.post("members/" + b.me["id"] + "/disable").is_success
    assert token.get("members").status_code == 401
    assert b.get("letters").status_code == 401
    assert a.get("letters/" + opened["id"]).json()["state"] == "cancelled"
    assert a.post("letters", json=question(b)).status_code == 422


def test_profiles_avatars_and_revocation(lab, people, robot_pixels):
    _, a, b = people
    profile = {k: a.me[k] for k in ("name", "avatar", "version")}
    assert a.put("me", json={**profile, "isolated": True}).status_code == 422
    for image in ["0" * 256, "z" * 256, "1" * 257, "<svg onload='bad'>"]:
        assert a.put("me", json={**profile, "avatar": image}).status_code == 422
    # The export is row-oriented. Web and plugin clients send one indexed string.
    assert a.put("me", json={**profile, "avatar": robot_pixels}).status_code == 422
    robot = "".join(robot_pixels)
    assert a.put("me", json={**profile, "avatar": robot, "name": "阿星"}).is_success
    assert a.put("me", json=profile).status_code == 409
    found = b.get("members", params={"q": "阿星"}).json()["members"]
    assert len(found) == 1 and found[0]["avatar"] == robot
    assert "password" not in found[0] and "handle" not in found[0]
    key = lab.token(a)
    agent = lab.client(key)
    for url in ["invites", "tokens"]:
        assert agent.get(url).status_code == 403
    assert agent.put("me", json=profile).status_code == 403
    token = a.get("tokens").json()[0]
    assert key not in a.get("tokens").text
    b.delete("tokens/" + token["id"])
    assert agent.get("members").is_success
    a.delete("tokens/" + token["id"])
    assert agent.get("members").status_code == 401
    old = lab.client(lab.token(a))
    other = lab.client()
    other.post("login", json={"handle": "sandy", "password": PASSWORD})
    assert other.get("me").is_success
    assert a.post(
        "password", json={"current": PASSWORD, "password": secrets.token_hex()}
    ).is_success
    assert all(c.get("me").status_code == 401 for c in (other, old))
    assert a.get("me").is_success


def test_consent_edit_private_release_and_participant_acl(lab, people):
    admin, a, b = people
    sender, reader = lab.client(lab.token(a)), lab.client(lab.token(b))
    body = question(b)
    draft = sender.post("letters", json=body).json()
    path = "letters/" + draft["id"]
    assert a.post("letters", json=body).json()["id"] == draft["id"]
    assert a.post("letters", json={**body, "topic": "另一个请求"}).status_code == 409
    assert a.post("letters", json=question(a)).status_code == 422
    for viewer in (admin, b, reader):
        assert not viewer.get("letters").json()["items"]
        assert viewer.get(path).status_code == 404
    action(sender, draft, "publish", 403)
    edit = {k: v for k, v in body.items() if k != "client_id"}
    edit.update(version=1, topic="核对产品演示")
    assert sender.put(path, json=edit).status_code == 403
    current = a.put(path, json=edit).json()
    action(a, draft, "publish", 409)
    shared = action(a, current, "publish")
    assert action(a, current, "publish") == shared
    assert b.get(path).json()["history"][0]["action"] == "publish"
    assert reader.get(path).status_code == 404
    assert reader.get("letters").json()["items"] == []
    assert admin.get(path).status_code == 404
    action(reader, shared, "accept", 403)
    action(a, shared, "accept", 403)
    accepted = action(b, shared, "accept")
    action(b, shared, "decline", 409)
    assert reader.get(path).json()["question"] == body["question"]
    reply = {
        "answer": "可演示",
        "source": "演示清单",
        "version": accepted["version"],
        "draft_version": 0,
    }
    assert a.put(path + "/reply", json=reply).status_code == 403
    assert reader.put(path + "/reply", json=reply).json()["draft"]["version"] == 1
    for viewer in (sender, a):
        assert "可演示" not in viewer.get(path).text
        assert "演示清单" not in viewer.get(path).text
        assert "draft" not in viewer.get(path).json()
    action(reader, accepted, "release", 403, draft_version=1)
    assert reader.put(path + "/reply", json=reply).status_code == 409
    updated = {**reply, "draft_version": 1, "answer": "仅可在沙盒中演示"}
    assert b.put(path + "/reply", json=updated).is_success
    action(b, accepted, "release", 409, draft_version=1)
    released = action(b, accepted, "release", draft_version=2)
    assert sender.get(path).json()["answer"] == updated["answer"]
    assert admin.get(path).status_code == 404
    assert not admin.get("letters").json()["items"]
    action(b, released, "done", 403)
    action(sender, released, "done", 403)
    done = action(a, released, "done")
    assert done["state"] == "done" and "draft" not in done
    assert [r["action"] for r in done["history"]] == [
        "prepare",
        "edit",
        "publish",
        "accept",
        "release",
        "done",
    ]


@pytest.mark.parametrize("end", ["decline", "cancel", "expire"])
def test_termination(lab, people, end):
    _, a, b = people
    pending = action(a, a.post("letters", json=question(b)).json(), "publish")
    accepted = action(b, pending, "accept")
    path = "letters/" + accepted["id"]
    agent = lab.client(lab.token(b))
    body = {"version": accepted["version"], "draft_version": 0, "answer": "尚未确认"}
    assert agent.put(path + "/reply", json=body).is_success
    if end == "expire":
        with lab.store.connect(write=True) as db:
            db.execute("UPDATE letters SET expires=?", (now() - 1,))
        action(b, accepted, "release", 409, draft_version=1)
        lab.store.tick()
    else:
        action(a if end == "cancel" else b, accepted, end)
    assert a.get(path).json()["state"] in ("declined", "expired", "cancelled")
    assert agent.get(path).status_code == 404
    action(b, accepted, "release", 409, draft_version=1)
    assert "尚未确认" not in a.get(path).text
    with lab.store.connect() as db:
        assert db.execute("SELECT count(*) FROM replies").fetchone()[0] == 0


def test_racing_clients_and_deduplicated_submits(people):
    _, a, b = people
    body = question(b)
    with ThreadPoolExecutor(6) as pool:
        responses = list(pool.map(lambda _: a.post("letters", json=body), range(6)))
        assert all(r.status_code == 201 for r in responses)
        assert len({r.json()["id"] for r in responses}) == 1
        letter = action(a, responses[0].json(), "publish")

        def submit(actor, step):
            return actor.post(
                "letters/" + letter["id"] + "/actions",
                json={"action": step, "version": letter["version"]},
            )

        futures = [pool.submit(submit, a, "cancel"), pool.submit(submit, b, "accept")]
        assert sorted(f.result().status_code for f in futures) == [200, 409]


def test_mailbox_paging_filter_and_search_across_100_letters(lab, people):
    admin, a, b = people
    unseen_agent = lab.client(lab.token(b))
    first = a.post("letters", json=question(b, topic="旧记录ABC")).json()
    for i in range(104):
        assert a.post("letters", json=question(b, topic=f"待发信 {i}")).is_success
    page = a.get("letters", params={"view": "pending", "limit": 4}).json()
    assert page["total"] == 105 and page["more"] and len(page["items"]) == 4
    tail = a.get("letters", params={"view": "drafts", "offset": 100}).json()
    assert len(tail["items"]) == 5 and not tail["more"]
    assert a.get("letters", params={"q": "记录abc"}).json()["items"][0]["id"] == first["id"]
    assert a.get("letters", params={"q": "LIN"}).json()["total"] == 105
    assert a.get("letters", params={"q": "%"}).json()["total"] == 0
    assert a.get("letters?view=invalid").status_code == 422
    action(a, first, "publish")
    assert a.get("letters?view=sent").json()["total"] == 1
    assert a.get("letters?view=pending").json()["total"] == 104
    assert b.get("letters?view=received").json()["total"] == 1
    for viewer in (admin, unseen_agent):
        assert viewer.get("letters", params={"q": "ABC"}).json() == {
            "total": 0,
            "items": [],
            "more": False,
        }


def test_websocket_privacy_refresh_and_revocation(lab, people):
    _, a, b = people
    ws_url = lab.url.replace("http://", "ws://") + "/api/v1/events"
    headers = {"Cookie": "desk_session=" + b.cookies["desk_session"]}
    with pytest.raises(InvalidStatus):
        connect(ws_url, proxy=None, origin="https://other.test", additional_headers=headers)
    with pytest.raises(InvalidStatus):
        connect(ws_url, proxy=None, origin=lab.url)
    with connect(ws_url, proxy=None, origin=lab.url, additional_headers=headers) as ws:
        assert json.loads(ws.recv(timeout=3)) == {"type": "sync"}
        person = next(p for p in a.get("members").json()["members"] if p["id"] == b.me["id"])
        assert set(person) == {"id", "name", "avatar", "version", "active"}
        draft = a.post("letters", json=question(b)).json()
        with pytest.raises(TimeoutError):
            ws.recv(timeout=1.2)
        action(a, draft, "publish")
        assert json.loads(ws.recv(timeout=4)) == {"type": "sync"}
        assert b.post("logout").is_success
        with pytest.raises(ConnectionClosed):
            ws.recv(timeout=4)
