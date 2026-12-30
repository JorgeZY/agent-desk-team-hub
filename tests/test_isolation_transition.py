"""Delivery policy is checked on both sides, including upgrade, rollback and restore."""

import json
import os
import secrets
import subprocess
import sys
from io import BytesIO
from zipfile import ZipFile

import httpx
import pytest
from fastapi import HTTPException
from test_agents import CARD, register, session, task
from test_isolation_server import Reviewer, exchange, strict_hub, uid  # noqa: F401
from test_plugin import pair
from test_town import display

from hub import db as storage
from hub import letters, manage
from hub.db import digest
from hub.security import Principal
from isolation.build import bundle
from isolation.server import create_app


def ordinary(lab, human):
    return session(lab, pair(lab, human)["token"], secrets.token_hex(32))


def test_cutover_preserves_drain_and_prevents_stale_delivery(lab, people, strict_hub):  # noqa: F811
    _, alice, bob = people
    state = strict_hub[0]
    state.protected = frozenset()
    source, old = ordinary(lab, alice), ordinary(lab, bob)
    role = register(old)
    data = source.post("plugin/send", json=task(role)).raise_for_status().json()
    key = data["id"]
    state.draining = frozenset({bob.me["id"]})
    info = bob.get("isolation/transition").raise_for_status().json()
    assert info["draining"] and not info["isolated"] and info["open"] == 1
    assert not info["roles"][0]["receiving"] and "ABCD-secret" not in json.dumps(info)
    assert not source.get("agents").json()["agents"]
    assert source.post("plugin/send", json=task(role)).status_code == 409
    assert old.get(f"plugin/{key}/envelope").is_success
    assert old.post(f"plugin/{key}/decide", json={"action": "decline", "version": 2}).is_success
    assert bob.get("isolation/transition").json()["open"] == 0

    state.protected = None
    source_c, fresh = Reviewer(lab, alice), Reviewer(lab, bob)
    assert old.get("plugin/inbox").status_code == 403
    assert fresh.post(fresh.sign("create", CARD)).status_code == 409
    assert fresh.post(fresh.sign("view", {"view": "envelope"}, letter=key)).status_code == 404
    new_role = fresh.act("create", {**CARD, "name": "新角色"})
    assert not source_c.act("view", {"view": "directory"})["agents"]
    state.draining = frozenset()
    roles = source_c.act("view", {"view": "directory"})["agents"]
    assert [item["agent_id"] for item in roles] == [new_role["agent_id"]]
    assert roles[0]["isolated"]
    with pytest.raises(httpx.HTTPStatusError) as error:
        source_c.send(role)
    assert error.value.response.status_code == 409
    assert source_c.send(new_role)


def test_strict_marketplace_and_screen_metadata(lab, people, strict_hub):  # noqa: F811
    _, alice, bob = people
    state = strict_hub[0]
    state.protected = frozenset()
    device, old, toggle = display(lab, bob)
    sender = ordinary(lab, alice)
    card = register(old)
    msg = task(card)
    sender.post("plugin/send", json=msg).raise_for_status()
    assert device.get("desk").json()["team"]["feed"]["in"][0]["topic"] == msg["topic"]
    state.protected = frozenset([bob.me["id"]])
    assert bob.get("me").json()["isolated"] and not alice.get("me").json()["isolated"]
    assert bob.get("isolation/transition").json()["screens"] == 1
    assert "feed" not in device.get("desk").json()["team"]
    assert bob.put(toggle, json={"enabled": True}).status_code == 403
    assert bob.put(toggle, json={"enabled": False}).is_success
    invitation = lab.client().post("pair/start").json()
    assert (
        bob.post("pair/approve", json={"code": invitation["code"], "with_desk": True}).status_code
        == 403
    )
    normal = alice.get("plugin/marketplace.zip")
    isolated = bob.get("plugin/marketplace.zip")
    assert isolated.content == normal.content
    assert isolated.headers["content-disposition"] == normal.headers["content-disposition"]
    assert "no-store" in isolated.headers["cache-control"]
    assert "plugins/hub/bin/wake.mjs" in ZipFile(BytesIO(normal.content)).namelist()
    with ZipFile(BytesIO(isolated.content)) as archive:
        metadata = json.loads(archive.read(".claude-plugin/marketplace.json"))
        assert metadata["name"] == "agent-team-hub"
        assert "plugins/hub/bin/wake.mjs" in archive.namelist()
        assert "plugins/hub/bin/review.mjs" in archive.namelist()
        for name, content in bundle().items():
            assert archive.read("plugins/hub/" + name) == content.encode()
        assert len(archive.namelist()) == len(bundle()) + 1


def test_cross_profile_opt_in_is_symmetric_and_revocable(lab, people, strict_hub):  # noqa: F811
    _, alice, bob = people
    state = strict_hub[0]
    state.protected = frozenset([alice.me["id"]])
    state.allow_mixed = False
    sender = Reviewer(lab, alice)
    receiver = ordinary(lab, bob)
    role = register(receiver)
    payload = task(role)
    bind = dict(agent=role["agent_id"], active=1, peer=bob.me["id"])
    assert sender.post(sender.sign("delegate", payload, **bind)).status_code == 409
    state.allow_mixed = True
    key = sender.send(role)
    state.allow_mixed = False
    decide = f"plugin/{key}/decide"
    accept = {"action": "accept", "version": 2, "role_version": role["version"]}
    assert receiver.post(decide, json=accept).status_code == 409
    assert receiver.post(decide, json={"action": "decline", "version": 2}).is_success


def test_cannot_switch_either_end_mid_delivery(exchange, strict_hub):  # noqa: F811
    sender, receiver, bind = exchange
    state = strict_hub[0]
    state.allow_mixed = True
    state.protected = frozenset([receiver.member])
    assert receiver.post(receiver.sign("start", {"version": 2}, **bind)).status_code == 409
    state.protected = None
    bind = {**bind, "job": uid()}
    receiver.act("start", {"version": 2}, **bind)
    state.protected = frozenset([receiver.member])
    body = {"version": 3, "draft_version": 0, "answer": "For isolated peers"}
    assert receiver.post(receiver.sign("reply", body, **bind)).status_code == 409
    state.protected = None
    bind = {**bind, "job": uid()}
    receiver.act("draft", {"version": 3}, **bind)
    receiver.act("reply", body, **bind)
    state.protected = frozenset([sender.member])
    read = sender.sign(
        "read",
        {"version": 4},
        letter=bind["letter"],
        agent=bind["agent"],
        peer=receiver.member,
        frozen=1,
    )
    assert sender.post(read).status_code == 409
    state.protected = frozenset()
    for participant in (sender, receiver):
        path = "letters/" + bind["letter"]
        assert participant.api.get(path).status_code == 404
        assert participant.api.post(path + "/read", json={}).status_code == 404
        assert not participant.api.get("plugin/inbox").json()["items"]


def test_backup_retains_required_profile_after_restore(exchange, lab, tmp_path):  # noqa: F811
    sender, receiver, bind = exchange
    receiver.act("start", {"version": 2}, **bind)
    restored = storage.Store(tmp_path / "restored")
    with manage.backup(lab.store).open("rb") as stream:
        manage.restore(restored, stream)
    restored.initialize()
    with restored.connect() as db:
        assert db.execute("SELECT count(*) FROM credentials").fetchone()[0] == 0
        assert db.execute("SELECT count(*) FROM isolated_agents").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM isolated_participants").fetchone()[0] == 2
        for actor in (sender, receiver):
            user = Principal(actor.member, False, "agent", uid(), digest(actor.proof), "plugin")
            with pytest.raises(HTTPException) as error:
                letters.lookup(db, user, bind["letter"])
            assert error.value.status_code == 404


def test_bootstrap_cannot_migrate_a_legacy_trial_before_the_factory(tmp_path):
    def bootstrap():
        return subprocess.run(
            [sys.executable, "-m", "hub.manage", "bootstrap"],
            env={**os.environ, "HUB_DATA": str(tmp_path)},
            capture_output=True,
            timeout=10,
        )

    store = storage.Store(tmp_path)
    first = bootstrap()
    assert first.returncode == 0 and first.stdout.strip() == store.bootstrap.read_bytes()
    with store.connect(write=True) as db:
        db.execute("DROP TABLE isolated_agents")
        db.execute("DROP TABLE isolated_participants")
        db.execute("PRAGMA user_version=5")
    blocked = bootstrap()
    assert blocked.returncode != 0 and not blocked.stdout
    with store.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 5
        assert not db.execute(
            "SELECT 1 FROM sqlite_master WHERE name='isolated_participants'"
        ).fetchone()
    store.initialize(legacy_protected=None)
    assert bootstrap().stdout == first.stdout


def test_v5_upgrade_keeps_ordinary_routes(lab, people, strict_hub):  # noqa: F811
    _, alice, bob = people
    strict_hub[0].protected = frozenset()
    sender, receiver = ordinary(lab, alice), ordinary(lab, bob)
    role = register(receiver)
    key = sender.post("plugin/send", json=task(role)).raise_for_status().json()["id"]
    with lab.store.connect(write=True) as db:
        db.execute("DROP TABLE isolated_agents")
        db.execute("DROP TABLE isolated_participants")
        db.execute("PRAGMA user_version=5")
    lab.store.initialize()
    with lab.store.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 8
        assert not db.execute("PRAGMA foreign_key_check").fetchall()
        assert not db.execute("SELECT 1 FROM isolated_participants").fetchone()
    assert receiver.get(f"plugin/{key}/envelope").raise_for_status().json()["state"] == "open"


@pytest.mark.parametrize("everyone", [False, True])
def test_v5_trial_backfill_protects_only_prior_members(exchange, lab, everyone):  # noqa: F811
    sender, receiver, bind = exchange
    with lab.store.connect(write=True) as db:
        db.execute("DROP TABLE isolated_agents")
        db.execute("DROP TABLE isolated_participants")
        db.execute("PRAGMA user_version=5")
    previous = None if everyone else frozenset({receiver.member})
    lab.store.initialize(legacy_protected=previous)
    # Subsequent launches can neither broaden nor drop the original label.
    lab.store.initialize()
    with lab.store.connect() as db:
        marked = {
            r[0]
            for r in db.execute(
                "SELECT member FROM isolated_participants WHERE letter=?", (bind["letter"],)
            )
        }
        assert marked == ({sender.member, receiver.member} if everyone else {receiver.member})
        assert not db.execute("SELECT 1 FROM isolated_agents").fetchone()
        actor = Principal(receiver.member, False, "agent", uid(), digest(receiver.proof), "plugin")
        with pytest.raises(HTTPException) as error:
            letters.lookup(db, actor, bind["letter"])
        assert error.value.status_code == 404


def test_invalid_draining_configuration_fails_closed(monkeypatch):
    monkeypatch.setenv("HUB_DRAINING_MEMBERS", "wrong")
    with pytest.raises(ValueError):
        create_app()
