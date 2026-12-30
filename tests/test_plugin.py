"""Real HTTP. The browser authorizes a connection but cannot impersonate a project."""

import json
import secrets
import sqlite3
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from zipfile import ZipFile

from handoff_client import draft_proof, read_accepted
from test_agents import CARD, session, task

from hub import db as storage
from hub import manage
from hub.marketplace import FILES, ROOT, SKILLS


def pair(lab, human, screen=False):
    anon = lab.client()
    p = anon.post("pair/start").json()
    assert "claim" in p and "code" in p
    assert anon.post("pair/claim", json={"claim": p["claim"]}).json() == {
        "pending": True,
        "protocol": "2",
    }
    ok = human.post("pair/approve", json={"code": p["code"], "with_desk": screen})
    assert ok.json() == {"approved": True}, ok.text
    assert human.post("pair/approve", json={"code": p["code"]}).status_code == 404
    result = anon.post("pair/claim", json={"claim": p["claim"]})
    assert result.status_code == 200, result.text
    assert anon.post("pair/claim", json={"claim": p["claim"]}).status_code == 404
    assert ("screen" in result.json()) == screen
    return result.json()


def test_private_market_download(lab, people):
    owner, a, b = people
    path = "plugin/marketplace.zip"
    assert lab.client().get(path).status_code == 401
    grant = pair(lab, a, True)
    for token in (grant["screen"], grant["token"], lab.token(a)):
        assert lab.client(token).get(path).status_code in (401, 403)
    result = b.get(path).raise_for_status()
    assert result.content == owner.get(path).content
    assert result.headers["content-type"] == "application/zip"
    assert result.headers["cache-control"] == "no-store"
    assert result.headers["content-disposition"] == (
        'attachment; filename="agent-team-hub-marketplace.zip"'
    )
    with ZipFile(BytesIO(result.content)) as package:
        assert package.testzip() is None
        assert set(package.namelist()) == set(FILES)
        market = json.loads(package.read(".claude-plugin/marketplace.json"))
        assert market["name"] == "agent-team-hub"
        assert "Agent Team Hub" in market["metadata"]["description"]
        (entry,) = market["plugins"]
        assert entry["source"] == "./plugins/hub"
        manifest = json.loads(package.read("plugins/hub/.claude-plugin/plugin.json"))
        assert entry["name"] == manifest["name"] == "hub"
        hooks = json.loads(package.read("plugins/hub/hooks/hooks.json"))["hooks"]
        assert hooks["UserPromptExpansion"][0]["matcher"] == "^hub:"
        assert {p.name for p in (ROOT / "plugins/hub/skills").iterdir() if p.is_dir()} == set(
            SKILLS
        )
        for skill in SKILLS:
            content = package.read(f"plugins/hub/skills/{skill}/SKILL.md").decode()
            assert f"\nname: {skill}\n" in content
            assert "desk:" not in content
        for name in FILES:
            assert package.read(name) == (ROOT / name).read_bytes().replace(b"\r\n", b"\n")
        for pattern in ("**/SKILL.md", "**/*.mjs", "**/hooks.json"):
            for file in (ROOT / "plugins/hub").glob(pattern):
                assert file.relative_to(ROOT).as_posix() in FILES


def test_legacy_plugin_must_upgrade_even_on_epoch_zero(lab, people):
    _, alice, _ = people
    grant = pair(lab, alice)
    assert grant["protocol"] == "2"
    client = session(lab, grant["token"], "f" * 64)
    assert client.get("plugin/mode").json()["protocol"] == "2"
    del client.headers["X-Desk-Mode"]
    assert client.get("plugin/inbox").status_code == 409
    client.headers["X-Desk-Mode"] = "0"
    del client.headers["X-Desk-Protocol"]
    assert client.post("pair/start").status_code == 426
    assert client.get("plugin/mode").status_code == 426
    assert client.get("plugin/inbox").status_code == 426
    assert client.post("agents", json=CARD).status_code == 426
    assert client.delete("plugin/connection").status_code == 200
    assert client.get("me").status_code == 401


def test_pair_scope_and_revocation(lab, people):
    owner, a, b = people
    grant = pair(lab, a, True)
    screen = lab.client(grant["screen"])
    plug = lab.client(grant["token"])
    legacy = lab.client(lab.token(a))
    assert plug.get("me").json()["id"] == a.me["id"]
    assert plug.get("plugin/inbox").status_code == 403
    assert plug.get("desk").status_code == 403
    assert legacy.get("desk").status_code == 403
    assert screen.get("desk").json() == a.get("desk").json()
    for path in ("members", "me", "tokens", "agents", "letters", "plugin/inbox", "invites"):
        assert screen.get(path).status_code == 401
    assert screen.post("agents", json=CARD).status_code == 401
    assert screen.post("agents/pulse").status_code == 401
    tokens = a.get("tokens").json()
    row = next(t for t in tokens if t["scope"] == "screen")
    assert row["seen"] and row["parent"] == grant["connection"]
    assert grant["token"] not in str(tokens) and grant["screen"] not in str(tokens)
    for foreign in [owner, b]:
        foreign.delete("tokens/" + grant["connection"])
    assert screen.get("desk").is_success
    a.delete("tokens/" + grant["connection"])
    assert screen.get("desk").status_code == 401
    assert plug.get("me").status_code == 401 and legacy.get("me").is_success
    grant = pair(lab, a, True)
    own = session(lab, grant["token"], "a" * 64)
    assert own.delete("plugin/connection").is_success
    assert lab.client(grant["screen"]).get("desk").status_code == 401
    assert own.get("me").status_code == 401


def test_pair_ttl_atomic_and_logout(lab, people):
    _, a, b = people
    anon = lab.client()
    p = anon.post("pair/start").json()
    code = {"code": p["code"]}
    claim = {"claim": p["claim"]}
    assert anon.post("pair/approve", json=code).status_code == 401
    assert lab.client(lab.token(a)).post("pair/approve", json=code).status_code == 403
    with lab.store.connect(write=True) as db:
        assert not any(
            v in str(tuple(db.execute("SELECT * FROM pairing").fetchone()))
            for v in (p["code"], p["claim"])
        )
        db.execute("UPDATE pairing SET expires=0")
    assert a.post("pair/approve", json=code).status_code == 404
    assert anon.post("pair/claim", json=claim).status_code == 404
    p = anon.post("pair/start").json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        jobs = [pool.submit(c.post, "pair/approve", json={"code": p["code"]}) for c in [a, b]]
        assert sorted(j.result().status_code for j in jobs) == [200, 404]
        jobs = [pool.submit(anon.post, "pair/claim", json={"claim": p["claim"]}) for _ in range(2)]
        assert sorted(j.result().status_code for j in jobs) == [200, 404]
    p = anon.post("pair/start").json()
    assert b.post("pair/approve", json={"code": p["code"]}).is_success
    b.post("logout")
    assert anon.post("pair/claim", json={"claim": p["claim"]}).status_code == 404


def test_confirmed_delivery(lab, people):
    owner, a, b = people
    ta, tb = pair(lab, a)["token"], pair(lab, b, True)
    s = session(lab, ta, "a" * 64)
    r = session(lab, tb["token"], "b" * 64)
    wrong = session(lab, tb["token"], "c" * 64)
    legacy = session(lab, lab.token(b), "b" * 64)
    screen = lab.client(tb["screen"])
    card = r.post("agents", json=CARD).json()
    msg = task(card)
    assert s.post("plugin/send", json={**msg, "agent_version": 2}).status_code == 409
    assert s.post("plugin/send", json={**msg, "recipient": b.me["id"]}).status_code == 422
    assert a.get("letters").json()["total"] == 0
    reply = s.post("plugin/send", json=msg)
    assert reply.is_success, reply.text
    letter = reply.json()
    key = letter["id"]
    assert s.post("plugin/send", json=msg).json()["id"] == key
    assert letter["state"] == "open" and letter["by_plugin"]
    assert r.get("letters/" + key).status_code == 404
    assert msg["question"] not in a.get("letters/" + key).text
    assert msg["question"] not in b.get("letters/" + key).text
    assert owner.get("letters/" + key).status_code == 404
    assert r.get("plugin/inbox").json()["items"][0]["id"] == key
    assert msg["topic"] not in r.get("plugin/inbox").text
    assert screen.get("desk").json()["team"]["slots"][0]["kind"] == "accept"
    assert msg["topic"] not in screen.get("desk").text
    assert wrong.get("plugin/inbox").json()["items"] == []
    accept = {"action": "accept", "version": letter["version"]}
    decide = f"plugin/{key}/decide"
    path = f"letters/{key}"
    for alien in [wrong, s, legacy, b, owner, screen]:
        assert alien.post(decide, json=accept).status_code in (401, 403, 404)
    assert b.post(path + "/actions", json=accept).status_code == 403
    assert r.post(decide, json=accept).status_code == 409
    accept["role_version"] = card["version"]
    assert r.post(decide, json=accept).json()["state"] == "accepted"
    assert r.post(decide, json=accept).status_code == 409
    assert legacy.get(path).status_code == 404
    answer = {"answer": "private answer", "source": "synthetic", "version": 3, "draft_version": 0}
    assert r.post(f"plugin/{key}/reply", json=answer).status_code == 409
    assert wrong.post(path + "/read").status_code == 404
    assert r.post(path + "/read").status_code == 409
    read = read_accepted(r, key)
    assert read["picked_at"] and read["question"] == msg["question"]
    assert wrong.post(f"plugin/{key}/reply", json=answer).status_code == 404
    assert b.put(path + "/reply", json=answer).status_code == 403
    assert r.put(path + "/reply", json=answer).status_code == 403
    answer.update(draft_proof(r, key))
    assert r.post(f"plugin/{key}/reply", json={**answer, "version": 1}).status_code == 409
    assert s.post(path + "/read").json()["answer"] is None
    assert r.post(f"plugin/{key}/reply", json=answer).json()["state"] == "replied"
    assert answer["answer"] not in a.get(path).text
    assert s.post(path + "/read").json()["answer"] == answer["answer"]
    assert session(lab, ta, "d" * 64).get(path).status_code == 404
    assert s.post(decide, json={"action": "done", "version": 4}).json()["state"] == "done"
    assert s.get("plugin/inbox").json()["items"] == []
    with lab.store.connect() as db:
        assert db.execute("SELECT count(*) FROM replies").fetchone()[0] == 0
    for actor, action in ((s, "cancel"), (r, "decline")):
        again = s.post("plugin/send", json=task(card)).json()
        result = actor.post(f"plugin/{again['id']}/decide", json={"action": action, "version": 2})
        assert result.is_success, result.text


def test_upgrade_v2_keeps_bindings(lab, people, tmp_path):
    _, a, b = people
    old = session(lab, lab.token(a), secrets.token_hex(32))
    card = old.post("agents", json=CARD).json()
    before = b.post("letters", json=task(card)).json()
    other = storage.Store(tmp_path / "old")
    other.folder.mkdir()
    with sqlite3.connect(other.path) as dst, lab.store.connect() as src:
        src.backup(dst)
        dst.executescript(
            "DROP TRIGGER disconnect_screen; DROP TABLE pairing; DROP TABLE connections;"
            "DROP TABLE letter_portraits; DROP TABLE plugin_mail; DROP TABLE plugin_agents; PRAGMA user_version=2;"
        )
    other.initialize()
    other.initialize()
    with other.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 8
        assert (
            db.execute(
                "SELECT agent_id FROM letter_routes WHERE letter=?", (before["id"],)
            ).fetchone()[0]
            == card["agent_id"]
        )
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_legacy_roles_require_opt_in_and_workflows_stay_separate(lab, people):
    _, a, b = people
    tag = "e" * 64
    old = session(lab, lab.token(b), tag)
    news = session(lab, pair(lab, b)["token"], tag)
    other = session(lab, pair(lab, b)["token"], "c" * 64)
    source = session(lab, pair(lab, a)["token"], "f" * 64)
    before = old.post("agents", json=CARD).raise_for_status().json()
    path = "agents/" + before["agent_id"]
    assert not before["plugin_ready"]
    msg = task(before)
    assert source.post("plugin/send", json=msg).status_code == 409
    assert source.post("letters", json=msg).status_code == 403
    draft = a.post("letters", json=msg).raise_for_status().json()
    assert source.post("plugin/send", json=msg).status_code == 404
    assert source.get("letters/" + draft["id"]).status_code == 404
    assert a.get("letters/" + draft["id"]).json()["state"] == "draft"
    edit = {**CARD, "paused": False, "version": 1}
    assert other.put(path, json=edit).status_code == 404
    assert news.post("agents/pulse").json()["bound"] == 0
    upgraded = news.put(path, json=edit).raise_for_status().json()
    assert upgraded["plugin_ready"] and upgraded["agent_id"] == before["agent_id"]
    assert old.post("agents/pulse").json()["bound"] == 0
    assert news.post("agents/pulse").json()["bound"] == 1
    for actor in [old, b]:
        assert actor.put(path, json={**edit, "version": 2}).status_code == 403
    assert a.post("letters", json=task(upgraded)).status_code == 409
    sent = source.post("plugin/send", json=task(upgraded)).raise_for_status().json()
    assert news.post("agents/pulse").json()["pending"] == 1
    assert news.post(
        "plugin/" + sent["id"] + "/decide",
        json={"action": "accept", "version": 2, "role_version": upgraded["version"]},
    ).is_success
    assert old.post("agents/pulse").json()["pending"] == 0
    assert old.get("letters").json()["total"] == 0
    assert news.get("letters").json()["total"] == 1


def test_restore_removes_pairings_and_leases_but_preserves_routes(lab, people, tmp_path):
    _, a, b = people
    source = session(lab, pair(lab, a, True)["token"], "b" * 64)
    destination = session(lab, pair(lab, b, True)["token"], "c" * 64)
    card = destination.post("agents", json=CARD).raise_for_status().json()
    source.post("plugin/send", json=task(card)).raise_for_status()
    pending = lab.client().post("pair/start").json()
    a.post("pair/approve", json={"code": pending["code"]}).raise_for_status()
    lab.client().post("pair/start").raise_for_status()
    restored = storage.Store(tmp_path / "restored-plugin")
    with manage.backup(lab.store).open("rb") as backup:
        manage.restore(restored, backup)
    restored.initialize()
    with restored.connect() as db:
        for table in ("pairing", "connections", "credentials", "invites"):
            assert not db.execute("SELECT * FROM " + table).fetchall()
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert db.execute("SELECT count(*) FROM plugin_agents").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM plugin_mail").fetchone()[0] == 1
        row = db.execute("SELECT * FROM agents").fetchone()
        assert not row["lease"] and row["seen"] == 0 and row["id"] == card["agent_id"]
