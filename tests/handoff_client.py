"""Exercise each HTTP boundary separately so races and lost responses can be tested."""

from uuid import uuid4

OWNER = "9" * 32


def prepare(actor, owner=OWNER):
    result = (
        actor.post("plugin/control/prepare", json={"listener": owner, "protocol": "handoff-v2"})
        .raise_for_status()
        .json()
    )
    assert result["protocol"] == "handoff-v2"
    return {"listener": owner, "challenge": result["challenge"]}


def enroll(actor, owner=OWNER, *, web=True, device=False):
    grant = {**prepare(actor, owner), "web": web, "device": device}
    result = actor.post("plugin/control/register", json=grant).raise_for_status().json()
    return {"listener": owner, "generation": result["generation"]}


def poll(actor, lease, busy=False):
    data = {"busy": busy, **lease}
    return actor.post("plugin/control", json=data).raise_for_status().json()["start"]


def reserve(actor, key, **overrides):
    data = {
        "operation": uuid4().hex,
        "intent": "start",
        "version": 2,
        "role_version": 1,
        "stage": "open",
        **overrides,
    }
    return actor.post(f"plugin/{key}/reserve", json=data)


def confirm(actor, booking, **overrides):
    proof = {k: booking[k] for k in ("operation", "reservation")}
    return actor.post(f"plugin/{booking['id']}/confirm", json={**proof, **overrides})


def pickup(actor, accepted, **overrides):
    proof = {key: accepted[key] for key in ("operation", "pickup")}
    return actor.post(f"letters/{accepted['id']}/read", json={**proof, **overrides})


def read_accepted(actor, key, item=None):
    item = item or actor.get(f"plugin/{key}/envelope").raise_for_status().json()
    booking = (
        reserve(
            actor,
            key,
            intent="read",
            stage="working" if item["picked_at"] else "accepted",
            version=item["version"],
            role_version=item["role_version"],
        )
        .raise_for_status()
        .json()
    )
    grant = confirm(actor, booking).raise_for_status().json()
    return pickup(actor, grant).raise_for_status().json()


def draft_proof(actor, key, item=None):
    item = item or actor.get(f"plugin/{key}/envelope").raise_for_status().json()
    role = {"version": item["version"], "role_version": item["role_version"]}
    return {**role, **actor.post(f"plugin/{key}/draft", json=role).raise_for_status().json()}


def ready(actor, accepted, **overrides):
    proof = {key: accepted[key] for key in ("operation", "pickup")}
    return actor.post(f"plugin/{accepted['id']}/ready", json={**proof, **overrides})
