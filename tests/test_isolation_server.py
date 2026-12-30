"""Approval broker against an opt-in real, single-worker Hub on loopback."""

import hmac
import json
import secrets
import time
from concurrent.futures import ThreadPoolExecutor

import conftest
import pytest
from test_agents import CARD, session, task
from test_plugin import pair

from hub.db import digest
from isolation.server import create_app


@pytest.fixture(autouse=True)
def strict_hub(monkeypatch):
    states = []

    def factory(*args, **kwargs):
        app = create_app(*args, **kwargs, members="*")
        states.append(app.state)
        return app

    monkeypatch.setattr(conftest, "create_app", factory)
    return states


def uid():
    return secrets.token_hex(16)


def approve_review(human, code):
    info = human.post("isolation/inspect", json={"code": code}).raise_for_status().json()
    assert info["purpose"] == "review" and not info["approved"]
    assert time.time() < info["until"] <= time.time() + 8 * 3600
    consent = dict(code=code, connection=info["connection"], purpose="review")
    return human.post("isolation/approve", json=consent).raise_for_status().json()


class Reviewer:
    def __init__(self, lab, human, grant=None, proof=None):
        self.lab = lab
        self.human = human
        self.grant = grant or pair(lab, human)
        self.proof = proof or secrets.token_hex(32)
        self.api = session(lab, self.grant["token"], self.proof)
        self.member = self.grant["member"]
        self.authorize()

    def authorize(self):
        policy = self.api.get("plugin/mode").raise_for_status().json()
        self.api.headers["X-Desk-Mode"] = str(policy["epoch"])
        invitation = self.api.post("isolation/request").raise_for_status().json()
        assert invitation["connection"] == self.grant["connection"]
        assert approve_review(self.human, invitation["code"])["approved"]
        record = (
            self.api.post("isolation/authorize", json={"claim": invitation["claim"]})
            .raise_for_status()
            .json()
        )
        self.key = bytes.fromhex(record["key"])
        assert self.api.post("pair/claim", json={"claim": invitation["claim"]}).status_code == 403
        assert (
            self.lab.client().post("pair/claim", json={"claim": invitation["claim"]}).status_code
            == 404
        )

    def sign(self, op, body, **kwargs):
        at = int(time.time())
        content = json.dumps(
            {
                "protocol": "teamhub-review-v2",
                "op": op,
                "body": body,
                "connection": self.grant["connection"],
                "member": self.member,
                "route": digest(self.proof),
                "instance": uid(),
                "stop": digest(uid()),
                "job": uid(),
                "revision": 1,
                "sources": digest("[]"),
                "issued": at,
                "expires": at + 40,
                "peer": self.member,
                "letter": None,
                "agent": None,
                "active": None,
                "frozen": None,
                **kwargs,
            },
            ensure_ascii=False,
        )
        return {
            "payload": content,
            "signature": hmac.digest(self.key, content.encode(), "sha256").hex(),
        }

    def post(self, data):
        return self.api.post("isolation/action", json=data)

    def act(self, op, body, **kwargs):
        return self.post(self.sign(op, body, **kwargs)).raise_for_status().json()

    def send(self, card, **overrides):
        body = {**task(card), **overrides}
        return self.act(
            "delegate", body, agent=card["agent_id"], active=card["version"], peer=card["owner"]
        )["id"]


@pytest.fixture
def exchange(lab, people):
    _, alice, bob = people
    sender, recipient = Reviewer(lab, alice), Reviewer(lab, bob)
    role = recipient.act("create", CARD)
    letter = sender.send(role)
    bind = dict(
        letter=letter,
        agent=role["agent_id"],
        frozen=1,
        active=1,
        peer=sender.member,
        instance=uid(),
        job=uid(),
        stop=digest(uid()),
    )
    return sender, recipient, bind


def test_requires_matching_browser_and_connection(lab, people):
    owner, alice, bob = people
    client = lab.client(pair(lab, bob)["token"])
    for account in (alice, owner, bob):
        info = client.post("pair/start").json()
        assert client.post("isolation/authorize", json={"claim": info["claim"]}).status_code == 403
        account.post("pair/approve", json={"code": info["code"]}).raise_for_status()
        response = client.post("isolation/authorize", json={"claim": info["claim"]})
        assert response.status_code == 403
        assert bob.post("isolation/inspect", json={"code": info["code"]}).status_code == 403

    info = client.post("isolation/request").raise_for_status().json()
    claim, code = {"claim": info["claim"]}, {"code": info["code"]}
    assert bob.post("pair/approve", json=code).status_code == 404
    assert alice.post("isolation/inspect", json=code).status_code == 403
    assert owner.post("isolation/inspect", json=code).status_code == 403
    wrong = dict(**code, purpose="review", connection=uid())
    assert bob.post("isolation/approve", json=wrong).status_code == 403
    assert client.post("isolation/authorize", json=claim).status_code == 403
    approval = approve_review(bob, info["code"])
    assert approval["connection"] == info["connection"]
    assert bob.post("isolation/inspect", json=code).status_code == 403
    other = lab.client(pair(lab, bob)["token"])
    assert other.post("isolation/authorize", json=claim).status_code == 403
    assert client.post("isolation/authorize", json=claim).status_code == 200
    assert client.post("isolation/authorize", json=claim).status_code == 403


@pytest.mark.parametrize("invalidated", ["logout", "disconnect", "expiry", "superseded"])
def test_approval_claim_requires_live_grants(lab, people, strict_hub, invalidated):
    bob = people[2]
    grant = pair(lab, bob)
    client = lab.client(grant["token"])
    request = client.post("isolation/request").raise_for_status().json()
    assert approve_review(bob, request["code"])["approved"]
    if invalidated == "logout":
        bob.post("logout").raise_for_status()
    elif invalidated == "disconnect":
        bob.delete("tokens/" + grant["connection"]).raise_for_status()
    elif invalidated == "expiry":
        strict_hub[0].review_requests[digest(request["claim"])].expires = 0
    else:
        newer = client.post("isolation/request").raise_for_status().json()
        approve_review(bob, newer["code"])
        client.post("isolation/authorize", json={"claim": newer["claim"]}).raise_for_status()
    denied = client.post("isolation/authorize", json={"claim": request["claim"]})
    assert denied.status_code in (401, 403) and "key" not in denied.json()


def test_mixed_hub_legacy_sender_and_isolated_recipient(lab, people, strict_hub):
    _, alice, bob = people
    raw = bob.me["id"]
    with pytest.raises(ValueError):
        create_app(members="invalid")
    assert create_app(members=raw).state.protected == {raw}
    strict_hub[0].protected = frozenset([raw])
    strict_hub[0].allow_mixed = False
    recipient = Reviewer(lab, bob)
    role = recipient.act("create", CARD)
    old = session(lab, pair(lab, alice)["token"], secrets.token_hex(32))
    assert old.get("agents").json()["agents"] == []
    assert old.post("plugin/send", json=task(role)).status_code == 409
    strict_hub[0].allow_mixed = True
    assert old.get("agents").json()["agents"][0]["isolated"]
    data = old.post("plugin/send", json=task(role)).raise_for_status().json()
    same_account = session(lab, pair(lab, bob)["token"], recipient.proof)
    assert same_account.get("plugin/inbox").status_code == 403
    assert old.get("plugin/inbox").is_success
    assert old.post("isolation/authorize", json={"claim": "a" * 43}).status_code == 403
    bind = dict(
        peer=alice.me["id"],
        agent=role["agent_id"],
        letter=data["id"],
        active=1,
        frozen=1,
        instance=uid(),
        job=uid(),
        stop=digest(uid()),
    )
    recipient.act("start", {"version": 2}, **bind)
    recipient.act("reply", {"version": 3, "answer": "已审核", "draft_version": 0}, **bind)
    assert old.post("letters/" + data["id"] + "/read", json={}).json()["answer"] == "已审核"


def test_old_paths_closed_and_one_authorized_delivery(exchange, lab, people):
    sender, receiver, bind = exchange
    key = bind["letter"]
    assert receiver.api.post("agents", json=CARD).status_code == 403
    assert sender.api.post("plugin/send", json={}).status_code == 403
    assert receiver.api.post(f"plugin/{key}/decide", json={}).status_code == 403
    assert receiver.api.get(f"plugin/{key}/envelope").status_code == 403
    assert receiver.api.get("plugin/inbox").status_code == 403
    assert receiver.api.get("agents").status_code == 403
    item = receiver.act("view", {"view": "envelope"}, letter=key)
    assert item["state"] == "open" and not item["picked_at"]
    start = receiver.sign("start", {"version": 2}, **bind)
    with ThreadPoolExecutor(2) as executor:
        responses = list(executor.map(receiver.post, [start, start]))
    assert sorted(r.status_code for r in responses) == [200, 409]
    data = next(r.json() for r in responses if r.is_success)
    assert data["question"] == "ABCD-secret" and data["picked_at"] and data["version"] == 3
    assert "history" not in data and "draft" not in data
    assert "answer" not in data
    admin, _, bob = people
    assert admin.get("letters/" + key).status_code == 404
    for identity in (sender.human, receiver.human):
        assert "question" not in identity.get("letters/" + key).json()
        assert "ABCD-secret" not in identity.get("letters").text
    for other in (
        receiver.api,
        lab.client(receiver.grant["token"]),
        session(lab, pair(lab, bob)["token"], receiver.proof),
        session(lab, lab.token(bob), receiver.proof),
    ):
        assert other.get("letters/" + key).status_code == 403
        assert other.post(f"letters/{key}/read", json={}).status_code == 403
        assert other.post(f"plugin/{key}/reply", json={}).status_code == 403
    body = dict(version=3, draft_version=0, answer="机密测试答复", source="公开材料")
    reply = receiver.sign("reply", body, **bind)
    assert receiver.post(reply).status_code == 200
    assert receiver.post(reply).status_code == 409
    out = sender.act("read", {"version": 4}, **{**bind, "active": None, "peer": receiver.member})
    assert out["answer"] == body["answer"] and out["source"] == body["source"]
    assert not any(
        v in sender.human.get(f"letters/{key}").text for v in ("机密测试答复", "公开材料")
    )
    assert not any(v in admin.get("letters").text for v in ("机密测试答复", "公开材料"))


def test_signature_covers_route_versions_source_and_exact_text(exchange, lab):
    sender, receiver, bind = exchange
    packet = receiver.sign("start", {"version": 2}, **bind)
    for key in (
        "peer",
        "route",
        "member",
        "connection",
        "instance",
        "job",
        "revision",
        "stop",
        "frozen",
        "active",
        "letter",
        "sources",
        "expires",
        "body",
    ):
        forged = json.loads(packet["payload"])
        forged[key] = "changed"
        assert receiver.post({**packet, "payload": json.dumps(forged)}).status_code == 403
    alternate = session(lab, receiver.grant["token"], secrets.token_hex(32))
    assert alternate.post("isolation/action", json=packet).status_code == 403
    assert sender.post(packet).status_code == 403
    assert (
        receiver.post(receiver.sign("start", {"version": 2}, **bind, expires=1)).status_code == 403
    )
    assert receiver.post(packet).status_code == 200
    body = dict(version=3, draft_version=0, answer="final text", source="ref")
    proof = receiver.sign("reply", body, **bind)
    for marker in ("final text", "ref"):
        fake = {**proof, "payload": proof["payload"].replace(marker, "altered")}
        assert receiver.post(fake).status_code == 403
    secret = {**body, "answer": "sk-or-v1-" + "f" * 64}
    assert receiver.post(receiver.sign("reply", secret, **bind)).status_code == 422
    bind["job"] = uid()
    receiver.act("draft", {"version": 3}, **bind)
    assert receiver.post(receiver.sign("reply", {**body, "other": 1}, **bind)).status_code == 422
    receiver.authorize()
    assert receiver.post(proof).status_code == 403
    proof = receiver.sign("reply", body, **bind)
    receiver.human.post("logout").raise_for_status()
    assert receiver.post(proof).status_code == 403


def test_role_rotation_and_cancellation_prevent_old_release(exchange):
    sender, receiver, bind = exchange
    receiver.act("start", {"version": 2}, **bind)
    body = dict(version=3, draft_version=0, answer="confirmed", source="one")
    proof = receiver.sign("reply", body, **bind)
    role = receiver.act(
        "update",
        {**CARD, "paused": False, "version": 1, "name": "已更名"},
        agent=bind["agent"],
        active=1,
    )
    assert role["version"] == 2
    assert receiver.post(proof).status_code == 409
    bind.update(active=2, job=uid())
    receiver.act("draft", {"version": 3}, **bind)
    proof = receiver.sign("reply", body, **bind)
    sender.act("cancel", {"version": 3}, **{**bind, "active": None, "peer": receiver.member})
    assert receiver.post(proof).status_code == 409
    assert sender.act("view", {"view": "envelope"}, letter=bind["letter"])["state"] == "cancelled"


@pytest.mark.parametrize(
    "new_connection", [False, True], ids=["same_connection", "second_authorized_connection"]
)
def test_latest_draft_applies_to_route_across_authorized_connections(
    exchange, lab, people, new_connection
):
    sender, first, bind = exchange
    first.act("start", {"version": 2}, **bind)
    body = {"version": 3, "draft_version": 0}
    # A valid, already approved request is held back until the replacement draft reaches the Hub.
    older = first.sign("reply", {**body, "answer": "Older approved text"}, **bind)
    older_model = first.sign(
        "authorize_model", {"kind": "reply", "version": 3, "input_hash": digest(uid())}, **bind
    )
    second = first
    if new_connection:
        second = Reviewer(lab, people[2], proof=first.proof)
        assert first.grant["connection"] != second.grant["connection"]
    newer = {**bind, "job": uid(), "instance": uid()}
    assert second.act("draft", {"version": 3}, **newer)["picked_at"]
    assert first.post(older_model).status_code == 409
    first_result = first.post(older)
    second_result = second.post(
        second.sign("reply", {**body, "answer": "Latest approved text"}, **newer)
    )
    status = sender.act("view", {"view": "envelope"}, letter=bind["letter"])
    assert status["state"] == "replied"
    assert (first_result.status_code, second_result.status_code) == (409, 200)
    item = sender.act(
        "read",
        {"version": 4},
        peer=first.member,
        letter=bind["letter"],
        agent=bind["agent"],
        frozen=1,
    )
    assert item["answer"] == "Latest approved text"


def test_provider_authorization_is_separate_one_time_and_bound_to_the_review(exchange):
    _, receiver, bind = exchange
    receiver.act("start", {"version": 2}, **bind)
    data = dict(kind="reply", version=3, input_hash=digest(uid()))
    request = receiver.sign("authorize_model", data, sources=digest("one"), **bind)
    tampered = request["payload"].replace(data["input_hash"], digest("other"))
    assert receiver.post({**request, "payload": tampered}).status_code == 403
    with ThreadPoolExecutor(2) as workers:
        attempts = list(workers.map(receiver.post, [request, request]))
    assert sorted(r.status_code for r in attempts) == [200, 409]
    result = next(r for r in attempts if r.is_success).json()
    assert set(result) == {"until", "ticket"}
    assert time.time() < result["until"] <= time.time() + 5
    message = f"teamhub-model-ticket-v1\n{request['signature']}\n{result['until']}".encode("ascii")
    assert result["ticket"] == hmac.digest(receiver.key, message, "sha256").hex()
    assert receiver.post(receiver.sign("authorize_model", data, **bind)).status_code == 409
    redeem = receiver.sign(
        "redeem_model", {**data, "ticket": result["ticket"]}, sources=digest("one"), **bind
    )
    with ThreadPoolExecutor(2) as workers:
        attempts = list(workers.map(receiver.post, [redeem, redeem]))
    assert sorted(r.status_code for r in attempts) == [200, 409]
    ready = next(r for r in attempts if r.is_success).json()
    assert set(ready) == {"until", "proof"}
    assert time.time() < ready["until"] <= result["until"]
    message = f"teamhub-model-v2\n{redeem['signature']}\n{ready['until']}".encode("ascii")
    assert ready["proof"] == hmac.digest(receiver.key, message, "sha256").hex()
    assert receiver.act("view", {"view": "envelope"}, letter=bind["letter"])["state"] == "accepted"
    body = dict(version=3, draft_version=0, answer="Reviewed separately")
    assert receiver.act("reply", body, **bind)["state"] == "replied"


def test_provider_requires_a_live_matching_draft_or_a_deliverable_target(exchange, strict_hub):
    sender, receiver, bind = exchange
    data = dict(kind="reply", version=3, input_hash=digest(uid()))
    assert receiver.post(receiver.sign("authorize_model", data, **bind)).status_code == 409
    job = {**bind, "job": uid()}
    receiver.act("start", {"version": 2}, **job)
    swapped = {**job, "instance": uid()}
    assert receiver.post(receiver.sign("authorize_model", data, **swapped)).status_code == 409
    target = dict(peer=receiver.member, agent=bind["agent"], active=1)
    proposal = {**data, "kind": "delegate", "version": None}
    frozen = dict(**target, job=uid(), instance=uid(), stop=digest(uid()))
    reservation = sender.act("authorize_model", proposal, **frozen)
    strict_hub[0].draining = frozenset({receiver.member})
    redeem = sender.sign("redeem_model", {**proposal, "ticket": reservation["ticket"]}, **frozen)
    assert sender.post(redeem).status_code == 409
    assert sender.post(sender.sign("authorize_model", proposal, **target)).status_code == 409
    assert (
        sender.post(sender.sign("view", {"view": "mine"}, protocol="teamhub-review-v1")).status_code
        == 422
    )


@pytest.mark.parametrize("change", ["ticket", "input_hash", "sources", "instance", "expiry"])
def test_reservation_cannot_be_rebound_or_extended(exchange, monkeypatch, change):
    from isolation import server

    sender, receiver, bind = exchange
    target = dict(
        peer=receiver.member,
        agent=bind["agent"],
        active=1,
        instance=uid(),
        job=uid(),
        stop=digest(uid()),
    )
    body = dict(kind="delegate", version=None, input_hash=digest(uid()))
    reservation = sender.act("authorize_model", body, **target)
    body["ticket"] = reservation["ticket"]
    if change == "expiry":
        monkeypatch.setattr(server, "now", lambda: reservation["until"])
    elif change in ("ticket", "input_hash"):
        body[change] = digest(uid())
    else:
        target[change] = uid() if change == "instance" else digest(uid())
    assert sender.post(sender.sign("redeem_model", body, **target)).status_code == 409


def test_renewing_browser_authority_does_not_renew_a_draft(exchange):
    _, receiver, bind = exchange
    receiver.act("start", {"version": 2}, **bind)
    body = {"version": 3, "draft_version": 0, "answer": "Reviewed"}
    old = receiver.sign("reply", body, **bind)
    receiver.authorize()
    assert receiver.post(old).status_code == 403
    assert receiver.post(receiver.sign("reply", body, **bind)).status_code == 409
    fresh = {**bind, "job": uid()}
    receiver.act("draft", {"version": 3}, **fresh)
    assert receiver.act("reply", body, **fresh)["state"] == "replied"


def test_only_latest_draft_on_original_instance_can_release(exchange):
    _, receiver, bind = exchange
    receiver.act("start", {"version": 2}, **bind)
    body = dict(version=3, draft_version=0, answer="approved")
    previous = receiver.sign("reply", body, **bind)
    newer = {**bind, "job": uid()}
    receiver.act("draft", {"version": 3}, **newer)
    assert receiver.post(previous).status_code == 409
    read_only = {**bind, "job": uid()}
    receiver.act("read", {"version": 3}, **read_only)
    assert receiver.post(receiver.sign("reply", body, **read_only)).status_code == 409
    swapped = {**newer, "instance": uid()}
    assert receiver.post(receiver.sign("reply", body, **swapped)).status_code == 409
    newest = {**bind, "job": uid()}
    receiver.act("draft", {"version": 3}, **newest)
    assert receiver.post(receiver.sign("reply", body, **newest)).status_code == 200
