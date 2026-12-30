"""Check two-way questions with real HTTP clients, independent projects and scoped displays."""

import re

from conftest import action, question
from handoff_client import draft_proof, read_accepted
from test_agents import CARD, register, session, task
from test_plugin import pair

from hub.avatar import MAX_LENGTH, pocket
from hub.desk import DETAIL_BYTES, FEED_BYTES, FEED_LIMIT, PORTRAIT_BYTES, PORTRAIT_SLOT_BYTES

V2 = {"X-Desk-Feed": "2"}
PORTRAITS = {"X-Desk-Portraits": "1"}


def display(lab, member):
    grant = pair(lab, member, True)
    device = lab.client(grant["screen"])
    device.headers.update(V2)
    row = next(t for t in member.get("tokens").json() if t["parent"] == grant["connection"])
    toggle = f"tokens/{row['id']}/topics"
    assert "feed" not in device.get("desk").json()["team"]
    assert member.put(toggle, json={"enabled": True}).json() == {"enabled": True}
    return device, session(lab, grant["token"], "9" * 64), toggle


def read(device):
    result = device.get("desk").raise_for_status()
    assert len(result.content) <= FEED_BYTES
    return result.json()["team"]["feed"]


def test_two_way_feed_scopes_history_and_privacy(lab, people):
    admin, a, b = people
    own, s, gate = display(lab, a)
    other, r, _ = display(lab, b)
    third, _, _ = display(lab, admin)
    assert "feed" not in a.get("desk", headers=V2).json()["team"]
    for client in [admin, b, s, own]:
        assert client.put(gate, json={"enabled": True}).status_code in (401, 403, 404)
    assert s.get("desk", headers=V2).status_code == 403
    assert "online" not in s.get("members").text
    assert "availability" not in b.get("me").text
    role = r.post("agents", json=CARD).json()
    work = task(role)
    letter = s.post("plugin/send", json=work).raise_for_status().json()
    key = letter["id"]
    a.post("letters", json=question(b, topic="draft secret")).raise_for_status()
    # Rename does not retroactively change the agent a question was directed to.
    renamed = (
        r.put(
            "agents/" + role["agent_id"],
            json={**CARD, "name": "新名字", "mission": "新职责", "version": 1, "paused": False},
        )
        .raise_for_status()
        .json()
    )
    assert not read(third)["in"] and not read(third)["out"]
    x, y = read(own), read(other)
    assert x["notice"] == "" and y["notice"] == y["in"][0]["key"]
    assert not x["in"] and not y["out"] and x["out"][0]["key"] != y["notice"]
    assert re.fullmatch("[a-f0-9]{16}", y["notice"])
    for p, peer in [(x["out"][0], b), (y["in"][0], a)]:
        assert p == dict(
            key=p["key"],
            peer=peer.me["name"],
            agent=CARD["name"],
            avatar=CARD["avatar"],
            topic=work["topic"],
            stage="open",
        )
    assert work["topic"] not in r.get("plugin/inbox").text
    for participant in [a, b]:
        visible = participant.get("letters/" + key).raise_for_status().json()
        assert visible["mission"] == CARD["mission"] and visible["agent_name"] == CARD["name"]
        assert not {"question", "answer", "source", "draft"} & visible.keys()
    assert admin.get("letters/" + key).status_code == 404
    for device, side in ((own, "out"), (other, "in")):
        detail = device.get("desk", headers={"X-Desk-Details": "1"}).json()["team"]["feed"][side][0]
        assert detail == {**read(device)[side][0], "mission": CARD["mission"]}
        assert "新职责" not in str(detail) and work["question"] not in str(detail)

    def stage(value):
        for d, side in [(own, "out"), (other, "in")]:
            frame = read(d)
            assert len(frame[side]) == 1 and frame[side][0]["stage"] == value
            for private in (
                key,
                role["agent_id"],
                "draft secret",
                a.me["id"],
                b.me["id"],
                work["question"],
                "private answer",
                "新名字",
            ):
                assert private not in str(frame)

    path = f"plugin/{key}/decide"
    accept = {"action": "accept", "version": 2}
    assert r.post(path, json=accept).status_code == 409
    assert r.post(path, json={**accept, "role_version": role["version"]}).status_code == 409
    stage("open")
    r.post(path, json={**accept, "role_version": renamed["version"]}).raise_for_status()
    stage("accepted")
    assert r.post(f"letters/{key}/read").status_code == 409
    stage("accepted")
    assert read_accepted(r, key)["question"] == work["question"]
    stage("working")
    assert read(other)["notice"] == y["notice"] and not read(own)["notice"]
    answer = {"answer": "private answer", "version": 3, "draft_version": 0}
    assert r.post(f"plugin/{key}/reply", json=answer).status_code == 409
    stage("working")
    r.post(f"plugin/{key}/reply", json={**answer, **draft_proof(r, key)}).raise_for_status()
    stage("replied")
    assert read(own)["notice"] == x["out"][0]["key"]
    s.post(path, json={"action": "done", "version": 4}).raise_for_status()
    stage("done")
    for browser in (a, b):
        closed = browser.get(f"letters/{key}").raise_for_status().json()
        assert closed["picked_at"] <= closed["replied_at"] <= closed["updated"]
        assert not {"answer", "question", "history"}.intersection(closed)
    assert read(own)["notice"] == x["out"][0]["key"]
    a.put(gate, json={"enabled": False}).raise_for_status()
    assert "feed" not in own.get("desk").json()["team"]


def test_visitors_have_separate_roles_and_do_not_change_routing(lab, people):
    admin, a, b = people
    own, s, _ = display(lab, a)
    other, r, toggle = display(lab, b)
    other_session = lab.client(s.headers["Authorization"].split()[1])
    other_session.headers["X-Desk-Session"] = "a" * 64
    traveller = register(s, name="松果", avatar="a1" * 128)
    target = register(r, name="小獭", avatar="c3" * 128)
    request = task(target)
    agent = dict(from_agent_id=traveller["agent_id"], from_agent_version=traveller["version"])
    work = {**request, **agent}
    for invalid, status in (
        ({"from_agent_id": traveller["agent_id"]}, 422),
        ({"from_agent_version": 1}, 422),
        ({**agent, "from_agent_id": target["agent_id"]}, 422),
        ({**agent, "from_agent_version": 2}, 409),
        ({"sender_avatar": "panda"}, 422),
        ({"from_agent": "冒名"}, 422),
    ):
        assert s.post("plugin/send", json={**request, **invalid}).status_code == status
    assert other_session.post("plugin/send", json=work).status_code == 403
    assert b.get("letters").json()["total"] == 0
    sent = s.post("plugin/send", json=work).raise_for_status().json()
    assert not {"sender_avatar", "target_avatar", "from_agent"} & sent.keys()
    path = "letters/" + sent["id"]
    for actor, role in ((s, traveller), (r, target)):
        actor.put(
            "agents/" + role["agent_id"],
            json={**CARD, "name": "后来改名", "avatar": "panda", "version": 1, "paused": True},
        ).raise_for_status()
    assert s.post("plugin/send", json=work).raise_for_status().json() == sent
    assert s.post("plugin/send", json=request).status_code == 409
    assert s.get(path).status_code == 200 and other_session.get(path).status_code == 404
    assert admin.get(path).status_code == 404
    for viewer in (a, b):
        assert viewer.get("letters", params={"q": traveller["name"]}).json()["total"] == 1
        for item in (viewer.get(path).json(), viewer.get("letters").json()["items"][0]):
            assert item["sender_avatar"] == traveller["avatar"]
            assert item["target_avatar"] == target["avatar"]
            assert item["from_agent"] == traveller["name"]
            assert item["agent_name"] == target["name"]
            assert "from_agent_id" not in item
    for client, headers in ((other, {}), (other, {"X-Desk-Portraits": "10"}), (b, PORTRAITS)):
        legacy = client.get("desk", headers=headers).json()["team"]
        assert "peer_avatar" not in str(legacy) and "peer_agent" not in str(legacy)
    other.headers.update(PORTRAITS)
    frame = other.get("desk").json()["team"]
    for row in (frame["feed"]["in"][0], frame["slots"][0]):
        assert row["peer_avatar"] == traveller["avatar"] and row["peer_agent"] == traveller["name"]
        assert row["peer"] == a.me["name"]
        assert row["avatar"] == target["avatar"] and row["agent"] == target["name"]
    assert traveller["agent_id"] not in str(frame) and work["question"] not in str(frame)
    assert "mission" not in frame["feed"]["in"][0]
    outgoing = own.get("desk", headers=PORTRAITS).json()["team"]["feed"]["out"][0]
    assert outgoing["peer_avatar"] == b.me["avatar"] and outgoing["avatar"] == target["avatar"]
    assert "peer_agent" not in outgoing
    b.put(toggle, json={"enabled": False}).raise_for_status()
    compact = other.get("desk").raise_for_status()
    assert len(compact.content) <= PORTRAIT_SLOT_BYTES
    assert "feed" not in compact.json()["team"] and request["topic"] not in compact.text
    assert compact.json()["team"]["slots"] == frame["slots"]


def test_personal_portrait_snapshot_and_upgrade_from_v4(lab, people):
    _, a, b = people
    _, sender, _ = display(lab, a)
    device, receiver, _ = display(lab, b)
    device.headers.update(PORTRAITS)
    a.put("me", json={"name": "小林", "avatar": "de" * 128, "version": 1}).raise_for_status()
    target = register(receiver)
    old = sender.post("plugin/send", json=task(target)).raise_for_status().json()
    with lab.store.connect(write=True) as db:
        db.execute("DROP TABLE letter_portraits")
        db.execute("PRAGMA user_version=4")
    lab.store.initialize()
    lab.store.initialize()
    sender.post("plugin/send", json=task(target)).raise_for_status()
    a.put("me", json={"name": "小林", "avatar": "b1" * 128, "version": 2}).raise_for_status()
    frame = read(device)["in"]
    assert [p["peer_avatar"] for p in frame] == ["de" * 128, "b1" * 128]
    assert all("peer_agent" not in p and p["avatar"] == target["avatar"] for p in frame)
    assert "sender_avatar" not in a.get("letters/" + old["id"]).json()
    with lab.store.connect() as db:
        assert db.execute("PRAGMA user_version").fetchone()[0] == 8
        assert not db.execute("PRAGMA foreign_key_check").fetchall()


def test_hd_snapshots_validate_before_storage_and_only_shrink_for_desk(lab, people):
    _, a, b = people
    left, s, _ = display(lab, a)
    right, r, _ = display(lab, b)
    hd = "0_" * 2048 + "~" + "fffefa" * 63
    assert len(hd) == MAX_LENGTH
    design = "look1-270807132"
    compact = "01" * 512
    for bad in (
        "look1-00000000",
        "look1-0000000000",
        "look1-0000f0000",
        "look1-00000000!",
        "1" * 1024,
        "0" * 4096,
        "01" * 511,
        "1" * 7 + "0" * 1017,
        "11" * 512 + "~!abcde",
        "02" * 512 + "~123456",
        "0_" * 2048,
        hd + "b",
        hd + "~ffffff",
        "01" * 128 + "~123456",
        "00" * 2048 + "~ffffff",
        "01" * 2048 + "~" + "https://invalid",
    ):
        put = s.put("plugin/avatar", json={"avatar": bad, "version": 1})
        assert put.status_code == 422 and bad not in put.text
        assert r.post("agents", json={**CARD, "avatar": bad}).status_code == 422
    assert s.put("plugin/avatar", json={"avatar": design, "version": 1}).is_success
    assert b.put("me", json={"name": "小晴", "avatar": hd, "version": 1}).is_success
    assert a.get("me").json()["avatar"] == design
    assert b.get("me").json()["avatar"] == hd
    target = register(r, avatar=compact)
    sent = s.post("plugin/send", json=task(target)).raise_for_status().json()
    assert s.put("plugin/avatar", json={"avatar": "panda", "version": 2}).is_success
    assert r.put(
        "agents/" + target["agent_id"],
        json={**CARD, "avatar": hd, "paused": False, "version": target["version"]},
    ).is_success
    for browser in (a, b):
        row = browser.get("letters/" + sent["id"]).raise_for_status().json()
        assert row["sender_avatar"] == design and row["target_avatar"] == compact
    # Basic slots, the dual portrait protocol, and the feed all keep the same budget.
    assert b.get("desk").json()["team"]["slots"][0]["avatar"] == "8" * 256
    for device, direction, visitor in ((left, "out", "8" * 256), (right, "in", pocket(design))):
        for opts in ({}, PORTRAITS):
            result = device.get("desk", headers=opts).raise_for_status()
            assert (
                hd not in result.text and compact not in result.text and design not in result.text
            )
            team = result.json()["team"]
            rows = [team["feed"][direction][0], *team["slots"]]
            for row in rows:
                assert row["avatar"] == ("1" if opts else "8") * 256
                if opts:
                    assert row["peer_avatar"] == visitor
                else:
                    assert "peer_avatar" not in row
            if device is right:
                assert team["owner"]["avatar"] == "8" * 256


def test_feed_max_length_and_mixed_terminal_states(lab, people):
    _, a, b = people
    left, s, _ = display(lab, a)
    right, r, _ = display(lab, b)
    for person in [a, b]:
        person.put(
            "me", json={"name": "🪐" * 20, "avatar": "f" * 256, "version": 1}
        ).raise_for_status()
    couriers = {api: register(api, name="🎨" * 20, avatar="b" * 256) for api in (r, s)}
    for actor, default in [(r, s), (s, r)]:
        role = (
            actor.post(
                "agents",
                json={**CARD, "avatar": "f" * 256, "name": "💫" * 20, "mission": "🚀" * 240},
            )
            .raise_for_status()
            .json()
        )
        for i in range(FEED_LIMIT + 2):
            work = (
                default.post(
                    "plugin/send",
                    json={
                        **task(role),
                        "topic": "🌠" * 60,
                        "from_agent_id": couriers[default]["agent_id"],
                        "from_agent_version": 1,
                    },
                )
                .raise_for_status()
                .json()
            )
            if i in (2, 3):
                client, step = (actor, "decline") if i == 2 else (default, "cancel")
                client.post(
                    f"plugin/{work['id']}/decide", json={"action": step, "version": 2}
                ).raise_for_status()
    for device in (left, right):
        frame = read(device)
        detailed = device.get("desk", headers={"X-Desk-Details": "1"}).raise_for_status()
        assert FEED_BYTES < len(detailed.content) <= DETAIL_BYTES
        full = device.get("desk", headers={**PORTRAITS, "X-Desk-Details": "1"}).raise_for_status()
        assert len(detailed.content) < len(full.content) <= PORTRAIT_BYTES
        all_rows = full.json()["team"]
        assert all(r["peer_agent"] == "🎨" * 20 for r in all_rows["feed"]["in"])
        assert all(len(r["peer_avatar"]) == 256 for r in all_rows["slots"])
        for side in ("in", "out"):
            assert all(r["mission"] == "🚀" * 240 for r in detailed.json()["team"]["feed"][side])
            assert len(frame[side]) == FEED_LIMIT
            assert [p["stage"] for p in frame[side][-2:]] == ["cancelled", "declined"]
            assert all(len(p["topic"]) == 60 for p in frame[side])


def test_existing_screen_without_explicit_consent_and_invalid_opt_in(lab, people):
    _, a, b = people
    start = lab.client().post("pair/start").json()
    assert (
        a.post("pair/approve", json={"code": start["code"], "with_topics": True}).status_code == 422
    )
    assert a.post(
        "pair/approve", json={"code": start["code"], "with_topics": True, "with_desk": True}
    ).is_success
    result = lab.client().post("pair/claim", json={"claim": start["claim"]}).json()
    screen = lab.client(result["screen"])
    draft = a.post("letters", json=question(b)).json()
    action(a, draft, "publish")
    assert "feed" not in screen.get("desk", headers={"X-Desk-Details": "1"}).json()["team"]
    assert "feed" not in screen.get("desk").json()["team"]
    screen.headers.update(V2)
    assert read(screen)["out"][0]["agent"] == ""
    a.delete("tokens/" + result["connection"]).raise_for_status()
    assert screen.get("desk").status_code == 401
    with lab.store.connect() as db:
        assert not db.execute("SELECT 1 FROM screen_topics").fetchone()
