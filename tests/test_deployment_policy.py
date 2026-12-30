"""Restart the service on the same isolated database. Do not share live workers."""

import secrets
import sqlite3
from contextlib import contextmanager

import pytest
from conftest import running_hub
from test_agents import register, session, task
from test_plugin import pair

from hub.app import create_app
from hub.db import Store, digest


def waiting(human, topics=True):
    p = human.post("pair/start").raise_for_status().json()
    scope = dict(with_desk=topics, with_topics=topics)
    human.post("pair/approve", json={"code": p["code"], **scope}).raise_for_status()
    return {"claim": p["claim"]}


def snapshot(lab, tmp_path):
    store = Store(tmp_path / "restart")
    store.folder.mkdir()
    with sqlite3.connect(store.path) as dst, lab.store.connect() as src:
        src.backup(dst)
    return store


@contextmanager
def start(store, selection):
    with running_hub(create_app(store.folder, origin="", selection=selection)) as service:
        yield service.client()


@pytest.mark.parametrize("all_members", [False, True])
def test_deployment_round_trip_preserves_bindings_only(lab, people, tmp_path, all_members):
    _, alice, bob = people
    mid = bob.me["id"]
    proof = secrets.token_hex(32)
    plugin = lab.client().post("pair/claim", json=waiting(bob)).raise_for_status().json()
    role = register(session(lab, plugin["token"], proof))
    sender = session(lab, pair(lab, alice)["token"], "a" * 64)
    key = sender.post("plugin/send", json=task(role)).raise_for_status().json()["id"]
    pending = waiting(bob)
    unchanged = waiting(bob, topics=False)
    store = snapshot(lab, tmp_path)
    client = {"Authorization": "Bearer " + plugin["token"], "X-Desk-Session": proof}
    mail = f"plugin/{key}/envelope"
    with start(store, "none") as api:
        assert api.post("pair/claim", json=unchanged).status_code == 200
        assert api.get(mail, headers=client).status_code == 200
        with store.connect() as db:
            assert db.execute("SELECT count(*) FROM screen_topics").fetchone()[0] == 1
    for _ in range(2):
        with start(store, "*" if all_members else mid) as api:
            assert api.post("pair/claim", json=pending).status_code == 404
            assert api.get(mail, headers=client).status_code == 403
            policy = api.get("plugin/mode", headers=client).raise_for_status().json()
            assert policy["epoch"] == 1 and policy["isolated"]
            with store.connect() as db:
                assert not db.execute("SELECT 1 FROM screen_topics").fetchone()
                assert not db.execute("SELECT 1 FROM pairing_policy").fetchone()
    with start(store, "none") as api:
        assert api.get(mail, headers=client).status_code == 409
        assert api.get(mail, headers={**client, "X-Desk-Mode": "2"}).status_code == 404
        with store.connect() as db:
            assert tuple(db.execute("SELECT binding,version,lease FROM agents").fetchone()) == (
                digest(proof),
                3,
                None,
            )
            assert not db.execute("SELECT 1 FROM isolated_agents").fetchone()
            labels = {r[0] for r in db.execute("SELECT member FROM isolated_participants")}
            assert labels == ({mid, alice.me["id"]} if all_members else {mid})
            assert not db.execute("PRAGMA foreign_key_check").fetchall()


@pytest.mark.parametrize("case", ["mode", "epoch", "scope", "member", "missing"])
def test_claim_rechecks_approved_policy_even_if_pending_row_survives(lab, people, case):
    _, alice, bob = people
    claim = waiting(bob)
    with lab.store.connect(write=True) as db:
        if case == "mode":
            db.execute("INSERT INTO member_modes(member,forced) VALUES(?,1)", (bob.me["id"],))
        elif case == "epoch":
            db.execute("INSERT INTO member_modes(member,epoch) VALUES(?,2)", (bob.me["id"],))
        elif case == "scope":
            db.execute("UPDATE pairing SET with_desk=1")
        elif case == "member":
            db.execute("UPDATE pairing_policy SET member=?", (alice.me["id"],))
        else:
            db.execute("DELETE FROM pairing_policy")
    assert lab.client().post("pair/claim", json=claim).status_code == 404
    with lab.store.connect() as db:
        assert not db.execute("SELECT 1 FROM connections").fetchone()


def test_v7_upgrade_quarantines_unverifiable_work_once(lab, people, tmp_path):
    _, alice, bob = people
    sender = session(lab, pair(lab, alice)["token"], "a" * 64)
    receiver = session(lab, pair(lab, bob)["token"], "b" * 64)
    key = sender.post("plugin/send", json=task(register(receiver))).raise_for_status().json()["id"]
    claim = waiting(bob)
    store = snapshot(lab, tmp_path)
    with store.connect(write=True) as db:
        db.executescript("DROP TABLE deployment; DROP TABLE pairing_policy; PRAGMA user_version=7;")
    for _ in range(2):
        with start(store, "none") as api:
            assert api.post("pair/claim", json=claim).status_code == 404
            with store.connect() as db:
                assert db.execute("PRAGMA user_version").fetchone()[0] == 8
                assert db.execute("SELECT version FROM agents").fetchone()[0] == 2
                assert {
                    tuple(r) for r in db.execute("SELECT letter,member FROM isolated_participants")
                } == {(key, alice.me["id"]), (key, bob.me["id"])}
                assert not db.execute(
                    "SELECT 1 FROM member_modes WHERE isolated OR epoch<>1"
                ).fetchone()
