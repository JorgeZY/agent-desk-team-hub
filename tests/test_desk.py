import json

from conftest import action, question

from hub.desk import MAX_BYTES


def test_minimal_projection_and_budget(lab, people):
    admin, a, b = people
    assert lab.client(lab.token(a)).get("desk").status_code == 403
    assert lab.client().get("desk").status_code == 401
    for user in (a, b):
        state = user.get("me").json()
        profile = {k: state[k] for k in ("agent", "name", "avatar", "role", "skills", "version")}
        update = {**profile, "avatar": "f" * 256, "agent": "🦊" * 20, "name": "📬" * 20}
        assert user.put("me", json=update).is_success
    assert a.get("desk").json()["team"]["slots"] == []
    for i in range(6):
        letter = a.post(
            "letters", json=question(b, topic=f"private-{i}", question="private body")
        ).json()
        if i % 2:
            action(a, letter, "publish")
        else:
            draft = letter
    for user, kind in [(a, "send"), (b, "accept")]:
        response = user.get("desk")
        frame = response.json()["team"]
        assert set(frame) == {"v", "owner", "pending", "slots"}
        assert frame["pending"] == 3 and len(frame["slots"]) == 3
        assert len(response.content) <= MAX_BYTES
        for slot in frame["slots"]:
            assert set(slot) == {"kind", "peer", "avatar"}
            assert slot["kind"] == kind
        for private in (a.me["id"], b.me["id"], letter["id"], "private", "password", "question"):
            assert private not in response.text
    assert not admin.get("desk").json()["team"]["pending"]
    more = action(a, draft, "publish")
    view = b.get("desk").json()["team"]
    assert view["pending"] == 4 and len(view["slots"]) == 3
    accepted = action(b, more, "accept")
    assert b.get("letters").json()["items"][0]["id"] == accepted["id"]
    assert b.get("desk").json()["team"]["slots"][0]["kind"] == "reply"
    b.put(
        "letters/" + draft["id"] + "/reply",
        json={"version": accepted["version"], "draft_version": 0, "answer": "secret answer"},
    )
    action(b, accepted, "release", draft_version=1)
    result = a.get("desk").json()["team"]
    assert result["slots"][0]["kind"] == "review"
    assert "secret" not in json.dumps(result)
