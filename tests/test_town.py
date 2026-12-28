"""Check v4 with real HTTP clients, independent projects and scoped displays."""

import re

from conftest import action, question
from test_agents import CARD, session, task
from test_plugin import pair

from hub.desk import DETAIL_BYTES, FEED_BYTES, FEED_LIMIT

V2 = {"X-Desk-Feed": "2"}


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
    r.put(
        "agents/" + role["agent_id"],
        json={**CARD, "name": "新名字", "mission": "新职责", "version": 1, "paused": False},
    ).raise_for_status()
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
    r.post(path, json={"action": "accept", "version": 2}).raise_for_status()
    stage("accepted")
    r.post(f"letters/{key}/read").raise_for_status()
    stage("working")
    assert read(other)["notice"] == y["notice"] and not read(own)["notice"]
    r.post(
        f"plugin/{key}/reply", json={"answer": "private answer", "version": 3, "draft_version": 0}
    ).raise_for_status()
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


def test_feed_max_length_and_mixed_terminal_states(lab, people):
    _, a, b = people
    left, s, _ = display(lab, a)
    right, r, _ = display(lab, b)
    for person in [a, b]:
        person.put(
            "me", json={"name": "🪐" * 20, "avatar": "f" * 256, "version": 1}
        ).raise_for_status()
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
                default.post("plugin/send", json={**task(role), "topic": "🌠" * 60})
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
