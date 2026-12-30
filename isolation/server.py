"""Signed review operations for the unified Hub and legacy server entrypoint."""

import hashlib
import hmac
import json
import os
import secrets
from dataclasses import dataclass, field
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import StringConstraints, ValidationError

from hub import agents, letters, plugin
from hub import models as m
from hub.db import now
from hub.security import identify
from isolation.authorization import claim_review, denied

router = APIRouter(prefix="/api/v1/isolation")
Hash = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]


@dataclass(frozen=True)
class ModelTicket:
    value: str
    expires: int
    binding: tuple


@dataclass
class Reviewer:
    key: bytes
    expires: int
    browser: str
    used: dict[str, int] = field(default_factory=dict)
    tickets: dict[str, ModelTicket] = field(default_factory=dict)


@dataclass(frozen=True)
class DraftPermit:
    connection: str
    expires: int
    binding: tuple


@router.post("/authorize")
def authorize(request: Request, body: plugin.Exchange):
    """An independent browser approval, not just possession of a plug-in token.

    The secret is held only in the reviewer and this single Hub process. A new
    approval replaces the previous key. Restarting invalidates all old signatures.
    """
    state = request.app.state
    with state.store.connect(write=True) as db:
        user = identify(request, db)
        if user.scope != "plugin" or not user.isolated():
            raise denied()
        state.limiter.check("review", user.id, 12)
        at = now()
        approval = claim_review(state, db, user, body.claim)
        for cid, review in list(state.reviewers.items()):
            if review.expires <= at:
                del state.reviewers[cid]
        # A newly approved browser must not sign any of this connection's
        # former jobs, even when the caller supplies the same job identifiers.
        for slot, permit in list(state.drafts.items()):
            if permit.expires <= at or permit.connection == user.credential:
                del state.drafts[slot]
        review = Reviewer(secrets.token_bytes(32), approval.approved_until, approval.browser)
        state.reviewers[user.credential] = review
        return {"key": review.key.hex(), "expires": review.expires}


class Signed(m.Model):
    # The precise UTF-8 sequence is authenticated before a second JSON parse.
    payload: Annotated[str, StringConstraints(min_length=1, max_length=25000)]
    signature: Hash


class Permit(m.Model):
    protocol: Literal["teamhub-review-v2"]
    op: Literal[
        "create",
        "update",
        "delegate",
        "read",
        "start",
        "draft",
        "authorize_model",
        "redeem_model",
        "reply",
        "decline",
        "cancel",
        "done",
        "view",
    ]
    connection: m.ID
    member: m.ID
    route: Hash
    instance: m.ID
    stop: Hash
    job: m.ID
    revision: m.Version
    sources: Hash
    issued: int
    expires: int
    peer: m.ID
    agent: m.ID | None
    active: m.Version | None
    letter: m.ID | None
    frozen: m.Version | None
    body: dict


def consume(state, db, user, data):
    review = state.reviewers.get(user.credential)
    at = now()
    if (
        not user.isolated()
        or not review
        or review.expires <= at
        or not db.execute(
            "SELECT 1 FROM credentials WHERE id=? AND member=? AND kind='browser' AND expires>?",
            (review.browser, user.id, at),
        ).fetchone()
        or not hmac.compare_digest(
            hmac.new(review.key, data.payload.encode("utf8"), hashlib.sha256).hexdigest(),
            data.signature,
        )
    ):
        raise denied()
    p = Permit.model_validate_json(data.payload)
    if (p.connection, p.member, p.route) != (
        user.credential,
        user.id,
        user.plugin(),
    ) or not p.issued <= at < p.expires <= min(review.expires, p.issued + 60):
        raise denied()
    # All accesses occur under the same SQLite write lock. A read/start and
    # its single reply share a job. Changing revision never buys a second send.
    phase = "read" if p.op in ("start", "read", "draft") else "write"
    if p.op in ("authorize_model", "redeem_model"):
        phase = p.op
    key = phase + ":" + p.job
    if key in review.used:
        raise letters.conflict()
    if len(review.used) >= 4096:
        raise denied()
    review.used[key] = p.expires
    return review, p


def require(value):
    if not value:
        raise letters.conflict()


def delegate(db, user, p):
    body = plugin.Send.model_validate(p.body)
    require(p.agent == body.agent_id and p.active == body.agent_version and not p.letter)
    target = agents.target(db, p.agent, p.peer, p.active)
    require(target["plugin_ready"] and not p.frozen)
    draft = letters.create(db, user, body)
    require(draft["state"] == "draft" and draft["version"] == 1)
    row = plugin.routed(db, user, draft["id"], "sender")
    plugin.remember_portraits(db, user, row["id"], body)
    letters.apply_transition(db, user, row, m.Action(action="publish", version=1))
    return {"id": row["id"], "state": "open"}


class Version(m.Model):
    version: m.Version


def draft_binding(p, version):
    # The signed reply must originate from the most recent explicit draft
    # request for this letter, not an old read receipt or an inbox lookup.
    return (p.job, p.instance, p.stop, p.peer, p.agent, p.frozen, p.active, version)


class ModelInput(m.Model):
    kind: Literal["reply", "delegate"]
    version: m.Version | None
    input_hash: Hash


class RedeemModel(ModelInput):
    ticket: Hash


def current_draft(drafts, user, p, version):
    permit = drafts.get((user.id, user.route, p.letter))
    require(
        permit is not None
        and permit.expires > now()
        and permit.connection == user.credential
        and permit.binding == draft_binding(p, version)
    )
    return permit


def authorize_model(db, user, review, p, drafts, signature):
    """Recheck both parties after the client receives its one-use reservation."""
    preparing = p.op == "authorize_model"
    body = (ModelInput if preparing else RedeemModel).model_validate(p.body)
    letters.check_recipient(db, user, p.peer)
    require(p.agent and p.active and p.revision == 1)
    at = now()
    until = min(at + 5, p.expires, review.expires)
    binding = (
        p.route,
        p.letter,
        p.sources,
        body.kind,
        body.input_hash,
        draft_binding(p, body.version),
    )
    # A reservation alone cannot start an export. Even if the original
    # response arrived late, redemption must never extend its deadline.
    for key, ticket in list(review.tickets.items()):
        if ticket.expires <= at:
            del review.tickets[key]
    if not preparing:
        ticket = review.tickets.pop(p.job, None)
        require(
            ticket is not None
            and hmac.compare_digest(ticket.value, body.ticket)
            and ticket.binding == binding
        )
        until = min(until, ticket.expires)
    if body.kind == "delegate":
        require(p.letter is None and p.frozen is None and body.version is None)
        target = agents.target(db, p.agent, p.peer, p.active)
        require(target["plugin_ready"] and user.delivery_allowed(p.peer, bool(target["isolated"])))
    else:
        require(p.letter and body.version and p.frozen == p.active)
        row = plugin.routed(db, user, p.letter, "recipient")
        require(
            row["state"] == "accepted"
            and row["picked_at"]
            and row["version"] == body.version
            and row["agent_id"] == p.agent
            and row["agent_version"] == p.frozen
            and row["sender"] == p.peer
        )
        letters.check_delivery(db, user, row)
        card = agents.target(db, p.agent, user.id, p.active)
        require(card["binding"] == user.route and card["plugin_ready"])
        permit = current_draft(drafts, user, p, body.version)
        until = min(until, permit.expires, row["expires"])
    require(until > now())
    label = "teamhub-model-ticket-v1" if preparing else "teamhub-model-v2"
    message = f"{label}\n{signature}\n{until}".encode("ascii")
    value = hmac.digest(review.key, message, "sha256").hex()
    if preparing:
        review.tickets[p.job] = ModelTicket(value, until, binding)
        return {"until": until, "ticket": value}
    return {"until": until, "proof": value}


def perform(db, user, review, p, drafts):
    if p.op == "delegate":
        return delegate(db, user, p)
    if p.op in ("create", "update"):
        require(p.peer == user.id and not p.letter and not p.frozen)
        if p.op == "create":
            require(not p.agent and not p.active)
            return agents.create(db, user, m.Agent.model_validate(p.body))
        edit = m.EditAgent.model_validate(p.body)
        require(p.agent and edit.version == p.active)
        return agents.edit(db, user, p.agent, edit)

    body = (m.Answer if p.op == "reply" else Version).model_validate(p.body)
    outgoing = p.op in ("cancel", "done") or (p.op == "read" and p.active is None)
    row = plugin.routed(db, user, p.letter, "sender" if outgoing else "recipient")
    require(
        row["version"] == body.version
        and row["agent_id"] == p.agent
        and row["agent_version"] == p.frozen
        and row["recipient" if outgoing else "sender"] == p.peer
    )
    if p.op in ("decline", "cancel", "done"):
        letters.apply_transition(db, user, row, m.Action(action=p.op, version=body.version))
        return {"id": p.letter, "state": letters.FLOW[p.op][2]}
    if not outgoing:
        card = agents.target(db, p.agent, user.id, p.active)
        require(p.active and card["binding"] == user.route and card["plugin_ready"])
    # All reviewers in this single-worker Hub take the same SQLite write
    # lock. A newer draft supersedes the previous one across connections.
    slot = user.id, user.route, p.letter
    if p.op == "reply":
        current_draft(drafts, user, p, body.version)
        require(row["picked_at"] and not body.draft_version)
        draft = letters.save_answer(db, user, row, body)
        letters.apply_transition(
            db,
            user,
            row,
            m.Action(
                action="release", version=body.version, draft_version=draft["draft"]["version"]
            ),
        )
        del drafts[slot]
        return {"id": p.letter, "state": "replied"}
    if p.op == "start" and row["state"] == "open":
        letters.apply_transition(db, user, row, m.Action(action="accept", version=body.version))
    else:
        require(row["state"] in ("replied", "done") if outgoing else row["state"] == "accepted")
    # One actual fetch. Never forward history, previous drafts or local notes.
    item = letters.read_by_session(db, user, p.letter)
    if p.op in ("start", "draft"):
        drafts[slot] = DraftPermit(
            user.credential, min(p.issued + 600, review.expires), draft_binding(p, item["version"])
        )
    keys = [
        "id",
        "sender",
        "recipient",
        "agent_id",
        "agent_version",
        "version",
        "state",
        "picked_at",
        "agent_name",
        "topic",
        "question",
        "mission",
    ]
    if outgoing:
        keys += ["answer", "source"]
    return {k: item[k] for k in keys}


@router.post("/action")
def action(request: Request, data: Signed):
    with plugin.connected(request, write=True) as (db, user):
        try:
            review, permit = consume(request.app.state, db, user, data)
            if permit.op in ("authorize_model", "redeem_model"):
                return authorize_model(
                    db, user, review, permit, request.app.state.drafts, data.signature
                )
            if permit.op != "view":
                return perform(db, user, review, permit, request.app.state.drafts)
            # Even an envelope may contain a private topic or external label.
            # Use a small typed set of views, never proxy an arbitrary URL.
            if permit.body in ({"view": "mine"}, {"view": "directory"}):
                return agents.directory(db, user, mine=permit.body["view"] == "mine")
        except (ValidationError, json.JSONDecodeError) as exc:
            raise HTTPException(422, "审核格式无效") from exc
        # Render under the same write lock as the review authorization. A
        # newly activated policy must never inherit a previous reviewer's grant.
        if permit.body == {"view": "envelope"} and permit.letter:
            return plugin.envelope_view(db, user, permit.letter)
        page = permit.body.get("offset")
        if (
            type(page) is int
            and 0 <= page <= 1000000
            and permit.body == {"view": "progress", "offset": page}
        ):
            return plugin.inbox_view(db, user, page, "progress")
        raise denied()


def create_app(folder=None, origin=None, *, members=None):
    """Compatibility entry point for sites that already required isolation."""
    from hub.app import create_app as base_app

    selection = os.environ.get("HUB_ISOLATED_MEMBERS", "*") if members is None else members
    return base_app(folder, origin, selection=selection)
