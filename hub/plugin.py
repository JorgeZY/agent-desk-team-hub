"""Pair a personal client. Relay only confirmed, session-bound envelopes.

The plugin owns draft text, review codes, per-role notes and the local project locator.
This service enforces the two participants, route, versions and atomic delivery.
"""

import secrets
from contextlib import contextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import StringConstraints

from . import letters
from . import models as m
from .db import EVERYONE, alert, digest, expire, now
from .marketplace import archive
from .security import identify, issue

router = APIRouter()
PAIR_TTL = 300


@router.get("/plugin/marketplace.zip", response_class=Response)
def download(request: Request):
    with request.app.state.store.connect() as db:
        identify(request, db).human()
    return Response(
        archive(),
        media_type="application/zip",
        headers={"Content-Disposition": 'attachment; filename="agent-desk-marketplace.zip"'},
    )


class Approval(m.Model):
    code: Annotated[str, StringConstraints(pattern=r"^[A-Z2-9]{8}$")]
    with_desk: bool = False
    with_topics: bool = False


class Exchange(m.Model):
    claim: Annotated[str, StringConstraints(pattern=r"^[a-zA-Z0-9_-]{43}$")]


class Send(m.NewLetter):
    recipient: None = None
    agent_id: m.ID
    agent_version: m.Version


class Decision(m.Model):
    version: m.Version
    action: Literal["accept", "decline", "cancel", "done"]


def remote(request):
    return request.client.host if request.client else "unknown"


@router.post("/pair/start")
def start(request: Request):
    request.app.state.limiter.check("pair", remote(request), 40)
    with request.app.state.store.connect(write=True) as db:
        if (
            db.execute("SELECT count(*) FROM pairing WHERE expires>?", (now(),)).fetchone()[0]
            >= 128
        ):
            raise HTTPException(429, "暂时无法发起配对")
        claim = secrets.token_urlsafe(32)
        code = "".join(secrets.choice("ABCDEFGHJKLMNPQRSTUVWXYZ23456789") for _ in range(8))
        until = now() + PAIR_TTL
        db.execute(
            "INSERT INTO pairing(claim,code,expires) VALUES(?,?,?)",
            (digest(claim), digest(code), until),
        )
        return {"code": code, "claim": claim, "expires": until}


@router.post("/pair/approve")
def approve(request: Request, body: Approval):
    if body.with_topics and not body.with_desk:
        raise HTTPException(422, "请先选择连接 Agent Desk")
    with request.app.state.store.connect(write=True) as db:
        user = identify(request, db)
        user.human()
        request.app.state.limiter.check("approve", user.id, 10)
        if not db.execute(
            """UPDATE pairing SET approved_by=?,with_desk=? WHERE code=?
               AND expires>? AND approved_by IS NULL""",
            (
                user.credential,
                2 if body.with_topics else int(body.with_desk),
                digest(body.code),
                now(),
            ),
        ).rowcount:
            raise HTTPException(404, "配对码无效、已使用或已过期")
        return {"approved": True}


@router.post("/pair/claim")
def claim(request: Request, body: Exchange):
    request.app.state.limiter.check("claim", remote(request), 100)
    with request.app.state.store.connect(write=True) as db:
        row = db.execute(
            """SELECT p.*,c.member,c.expires AS auth_until,m.active
               FROM pairing p LEFT JOIN credentials c ON c.id=p.approved_by
               LEFT JOIN members m ON m.id=c.member WHERE p.claim=? AND p.expires>?""",
            (digest(body.claim), now()),
        ).fetchone()
        if not row:
            raise HTTPException(404, "请重新配对")
        if not row["approved_by"]:
            return {"pending": True}
        if not row["active"] or row["auth_until"] <= now():
            raise HTTPException(403, "请重新登录并配对")
        member = row["member"]
        if (
            db.execute(
                """SELECT count(*) FROM credentials c JOIN connections x ON x.credential=c.id
                 WHERE c.member=? AND x.scope='plugin' AND c.expires>?""",
                (member, now()),
            ).fetchone()[0]
            >= 8
        ):
            raise HTTPException(409, "请先断开闲置的插件连接")
        db.execute("DELETE FROM pairing WHERE claim=?", (row["claim"],))
        token = issue(db, member, "agent", "Claude Code", scope="plugin")
        key = db.execute("SELECT id FROM credentials WHERE digest=?", (digest(token),)).fetchone()[
            0
        ]
        result = {"token": token, "member": member, "connection": key}
        if row["with_desk"]:
            result["screen"] = issue(db, member, "agent", "Agent Desk", scope="screen", parent=key)
            if row["with_desk"] == 2:
                db.execute(
                    "INSERT INTO screen_topics SELECT id FROM credentials WHERE digest=?",
                    (digest(result["screen"]),),
                )
        return result


@contextmanager
def connected(request, *, write=False):
    with request.app.state.store.connect(write=write) as db:
        user = identify(request, db)
        user.plugin()
        request.app.state.limiter.check("plugin", user.id, 180)
        if write:
            expire(db, now())
        yield db, user


@router.delete("/plugin/connection")
def disconnect(request: Request):
    with connected(request, write=True) as (db, user):
        db.execute("DELETE FROM credentials WHERE id=?", (user.credential,))
        return {"ok": True}


@router.put("/plugin/avatar")
def portrait(request: Request, body: m.Portrait):
    """Only the signed-in member's portrait. A stale preview cannot overwrite a later edit."""
    with connected(request, write=True) as (db, user):
        row = db.execute(
            """UPDATE members SET avatar=?,version=version+1 WHERE id=? AND version=?
               RETURNING name, avatar, version""",
            (body.avatar, user.id, body.version),
        ).fetchone()
        if not row:
            raise letters.conflict()
        alert(db, EVERYONE)
        return dict(row)


# The old account mailbox is deliberately not used for a plugin decision.
# Only the paired route can act, also before content becomes visible on acceptance.
def routed(db, user, letter, role):
    where = (
        "l.sender=:me AND r.origin=:route"
        if role == "sender"
        else "l.recipient=:me AND a.owner=:me AND a.binding=:route AND l.sent IS NOT NULL"
    )
    row = db.execute(
        f"""SELECT {letters.COLUMNS} {letters.BASE}
        JOIN plugin_mail p ON p.letter=l.id WHERE l.id=:id AND {where}""",
        {"id": letter, **letters.audience(user)},
    ).fetchone()
    if not row:
        raise letters.missing()
    return row


@router.get("/plugin/inbox")
def inbox(request: Request, offset: int = Query(0, ge=0, le=1000000)):
    with connected(request) as (db, user):
        rows = db.execute(
            f"""SELECT {letters.COLUMNS},m.name AS peer
            {letters.BASE} JOIN members m ON m.id=CASE WHEN l.sender=:me THEN l.recipient ELSE l.sender END
            JOIN plugin_mail p ON p.letter=l.id WHERE (
             (l.recipient=:me AND a.owner=:me AND a.binding=:route AND l.expires>:at AND
               l.state IN ('accepted','open'))
             OR (l.sender=:me AND r.origin=:route AND l.state='replied'))
            ORDER BY l.updated DESC, l.rowid DESC LIMIT 26 OFFSET :offset""",
            {**letters.audience(user), "offset": offset},
        ).fetchall()
        items = []
        for row in rows[:25]:
            data = letters.summary(row)
            if row["state"] == "open":
                data.pop("topic")  # No sender-supplied task content before consent.
            items.append({**data, "peer": row["peer"]})
        return {"items": items, "more": len(rows) > 25}


@router.get("/plugin/{letter}/envelope")
def envelope(request: Request, letter: m.ID):
    with connected(request) as (db, user):
        row = db.execute(
            f"""SELECT {letters.COLUMNS},m.name AS peer {letters.BASE}
            JOIN plugin_mail p ON p.letter=l.id
            JOIN members m ON m.id=CASE WHEN l.sender=:me THEN l.recipient ELSE l.sender END
            WHERE l.id=:id AND ((l.sender=:me AND r.origin=:route)
              OR (l.recipient=:me AND a.owner=:me AND a.binding=:route AND l.sent IS NOT NULL))""",
            {"id": letter, **letters.audience(user)},
        ).fetchone()
        if not row:
            raise letters.missing()
        actions = [
            name
            for name, (states, role, _) in letters.FLOW.items()
            if name in ("accept", "decline", "cancel", "done")
            and row["state"] in states
            and row[role] == user.id
        ]
        result = letters.summary(row)
        if row["recipient"] == user.id and row["state"] == "open":
            result.pop("topic")
        return {**result, "allowed": actions, "peer": row["peer"]}


@router.post("/plugin/send")
def send(request: Request, body: Send):
    with connected(request, write=True) as (db, user):
        draft = letters.create(db, user, body)
        if draft["state"] != "draft":
            if draft["by_plugin"]:
                return letters.summary(routed(db, user, draft["id"], "sender"))
            raise letters.conflict()
        if draft["version"] != 1:
            raise letters.conflict()
        row = routed(db, user, draft["id"], "sender")
        letters.apply_transition(db, user, row, m.Action(action="publish", version=1))
        return letters.summary(routed(db, user, row["id"], "sender"))


@router.post("/plugin/{letter}/decide")
def decide(request: Request, letter: m.ID, body: Decision):
    with connected(request, write=True) as (db, user):
        role = "sender" if body.action in ("cancel", "done") else "recipient"
        row = routed(db, user, letter, role)
        letters.apply_transition(db, user, row, m.Action(**body.model_dump()))
        return {"id": letter, "state": letters.FLOW[body.action][2]}


@router.post("/plugin/{letter}/reply")
def reply(request: Request, letter: m.ID, body: m.Answer):
    with connected(request, write=True) as (db, user):
        row = routed(db, user, letter, "recipient")
        if not row["picked_at"]:
            raise HTTPException(409, "请先在原会话读取任务")
        draft = letters.save_answer(db, user, row, body)
        letters.apply_transition(
            db,
            user,
            row,
            m.Action(
                action="release", version=body.version, draft_version=draft["draft"]["version"]
            ),
        )
        return {"id": letter, "state": "replied"}
