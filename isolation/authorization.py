"""Separate, one-use browser approval for an already paired review terminal."""

import secrets
from dataclasses import dataclass
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import StringConstraints

from hub import models as m
from hub.db import digest, now
from hub.security import identify

router = APIRouter(prefix="/api/v1/isolation")
MAX_GRANT = 8 * 60 * 60


def denied():
    return HTTPException(403, "请在独立审核终端重新授权")


@dataclass
class Approval:
    member: str
    connection: str
    code_hash: str
    expires: int
    browser: str | None = None
    approved_until: int = 0


class Code(m.Model):
    code: Annotated[str, StringConstraints(pattern=r"^[A-Z2-9]{8}$")]


class Consent(Code):
    purpose: Literal["review"]
    connection: m.ID


@router.post("/request")
def request_review(request: Request):
    state = request.app.state
    with state.store.connect(write=True) as db:
        user = identify(request, db)
        if user.scope != "plugin" or not user.isolated():
            raise denied()
        state.limiter.check("review-request", user.id, 12)
        at = now()
        pending = state.review_requests
        for key, approval in list(pending.items()):
            if approval.expires <= at:
                del pending[key]
        if len(pending) >= 128:
            raise HTTPException(429, "请稍后再申请审核授权")
        claim = secrets.token_urlsafe(32)
        code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
        if any(v.code_hash == digest(code) for v in pending.values()):
            raise denied()
        pending[digest(claim)] = Approval(user.id, user.credential, digest(code), at + 300)
        return {
            "purpose": "review",
            "code": code,
            "claim": claim,
            "connection": user.credential,
            "expires": at + 300,
        }


def browser_request(request, body, *, approve):
    state = request.app.state
    with state.store.connect(write=True) as db:
        user = identify(request, db)
        user.human()
        state.limiter.check("review-approval", user.id, 30)
        at = now()
        code_hash = digest(body.code)
        approval = next(
            (v for v in state.review_requests.values() if v.code_hash == code_hash), None
        )
        if (
            not approval
            or not user.isolated()
            or approval.member != user.id
            or approval.expires <= at
            or approval.browser is not None
        ):
            raise denied()
        row = db.execute(
            """SELECT p.label,p.created,min(p.expires,b.expires) AS until
               FROM credentials p JOIN connections c ON c.credential=p.id
               JOIN credentials b ON b.member=p.member
               WHERE c.scope='plugin' AND p.id=? AND p.member=? AND b.id=? AND b.kind='browser'""",
            (approval.connection, user.id, user.credential),
        ).fetchone()
        if not row or row["until"] <= at:
            raise denied()
        until = min(row["until"], at + MAX_GRANT)
        if approve:
            if body.connection != approval.connection:
                raise denied()
            approval.browser = user.credential
            approval.approved_until = until
        return {
            "approved": approve,
            "purpose": "review",
            "connection": approval.connection,
            "label": row["label"],
            "created": row["created"],
            "until": until,
        }


@router.post("/inspect")
def inspect(request: Request, body: Code):
    return browser_request(request, body, approve=False)


@router.post("/approve")
def approve(request: Request, body: Consent):
    return browser_request(request, body, approve=True)


def claim_review(state, db, user, claim):
    key, at = digest(claim), now()
    item = state.review_requests.get(key)
    if (
        not item
        or item.expires <= at
        or not item.browser
        or item.approved_until <= at
        or (item.member, item.connection) != (user.id, user.credential)
        or not db.execute(
            "SELECT 1 FROM credentials WHERE id=? AND member=? AND kind='browser' AND expires>?",
            (item.browser, user.id, at),
        ).fetchone()
    ):
        raise denied()
    # Outstanding browser approvals for this connection cannot displace
    # the terminal which just claimed a fresh grant.
    for request_id, pending in list(state.review_requests.items()):
        if pending.connection == item.connection:
            del state.review_requests[request_id]
    return item


@router.get("/transition")
def transition(request: Request):
    """The member's own cutover inventory. No route, credentials or message contents."""
    with request.app.state.store.connect() as db:
        user = identify(request, db)
        user.human()
        roles = db.execute(
            """SELECT a.name, a.paused, ia.agent IS NOT NULL AS isolated
               FROM agents a LEFT JOIN isolated_agents ia ON ia.agent=a.id
               WHERE a.owner=? ORDER BY a.created,a.rowid""",
            (user.id,),
        ).fetchall()
        open_count = db.execute(
            """SELECT count(*) FROM letters WHERE (sender=? OR recipient=?)
               AND state IN ('open','accepted','replied')""",
            (user.id, user.id),
        ).fetchone()[0]
        screens = db.execute(
            """SELECT count(*) FROM screen_topics t JOIN credentials c ON c.id=t.credential
               WHERE c.member=? AND c.expires>?""",
            (user.id, now()),
        ).fetchone()[0]
        return {
            "isolated": user.isolated(),
            "draining": user.id in user.draining,
            "mixed": user.mixed,
            "open": open_count,
            "screens": screens,
            "roles": [
                {
                    "name": r["name"],
                    "paused": bool(r["paused"]),
                    "isolated": bool(r["isolated"]),
                    "receiving": not r["paused"]
                    and user.delivery_allowed(user.id, bool(r["isolated"])),
                }
                for r in roles
            ],
        }
