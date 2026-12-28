"""Consent boundaries and transitions. Call inside Store.connect(write=True) for mutations."""

import json

from fastapi import HTTPException

from . import models as m
from .db import alert, digest, event, now, uid
from .security import Principal

ACTIVE = ("draft", "open", "accepted")
# action -> allowed state(s), who can perform it, resulting state
FLOW = {
    "publish": (("draft",), "sender", "open"),
    "accept": (("open",), "recipient", "accepted"),
    "decline": (("open", "accepted"), "recipient", "declined"),
    "cancel": (ACTIVE, "sender", "cancelled"),
    "release": (("accepted",), "recipient", "replied"),
    "done": (("replied",), "sender", "done"),
}


def missing():
    return HTTPException(404, "这封信不存在或不可见")


def conflict():
    return HTTPException(409, "内容或状态已改变，请重新打开核对")


def lookup(db, user: Principal, letter: str):
    row = db.execute("SELECT * FROM letters WHERE id=?", (letter,)).fetchone()
    if not row:
        raise missing()
    if user.id == row["sender"]:
        return row
    if user.id != row["recipient"] or not row["sent"]:
        raise missing()
    if user.kind == "agent" and row["state"] not in ("accepted", "replied", "done"):
        raise missing()
    return row


def summary(row):
    return {
        k: row[k]
        for k in (
            "id",
            "sender",
            "recipient",
            "topic",
            "state",
            "version",
            "created",
            "updated",
            "expires",
            "ttl",
            "sent",
            "accepted",
        )
    }


def inbox(db, user: Principal, offset=0, limit=100, view="all", q=""):
    # Visibility applies before counting, searching or paging, including MCP requests.
    filters = {
        "all": "1",
        "pending": """((sender=:me AND state IN ('draft','replied')) OR
                       (recipient=:me AND state IN ('open','accepted')))""",
        "received": "recipient=:me",
        "sent": "sender=:me AND sent IS NOT NULL",
        "drafts": "sender=:me AND state='draft'",
    }
    where = f"""FROM letters l JOIN members m ON
             m.id=CASE WHEN l.sender=:me THEN l.recipient ELSE l.sender END
             WHERE (sender=:me OR (recipient=:me AND sent IS NOT NULL
                    AND (:browser OR state IN ('accepted','replied','done'))))
             AND ({filters[view]})
             AND (:q='' OR instr(lower(l.topic),lower(:q))>0
                   OR instr(lower(m.name),lower(:q))>0 OR instr(lower(m.agent),lower(:q))>0)"""
    params = {
        "me": user.id,
        "browser": user.kind == "browser",
        "q": q.strip(),
        "limit": limit,
        "offset": offset,
    }
    total = db.execute("SELECT count(*) " + where, params).fetchone()[0]
    rows = db.execute(
        f"""SELECT l.* {where}
            ORDER BY state IN ('draft','open','accepted','replied') DESC, updated DESC,
                     (SELECT h.rowid FROM history h WHERE h.letter=l.id AND h.version=l.version) DESC
            LIMIT :limit OFFSET :offset""",
        params,
    ).fetchall()
    return {"items": [summary(r) for r in rows], "more": offset + len(rows) < total, "total": total}


def detail(db, user: Principal, row):
    data = {
        **summary(row),
        "question": row["question"],
        "answer": row["answer"],
        "source": row["source"],
    }
    if user.id == row["recipient"] and row["state"] == "accepted":
        draft = db.execute(
            "SELECT answer,source,version FROM replies WHERE letter=?", (row["id"],)
        ).fetchone()
        data["draft"] = dict(draft) if draft else None
    data["history"] = [
        dict(r)
        for r in db.execute(
            "SELECT actor,action,at FROM history WHERE letter=? AND version>=? ORDER BY version",
            (
                row["id"],
                1
                if user.id == row["sender"]
                else db.execute(
                    "SELECT version FROM history WHERE letter=? AND action='publish'", (row["id"],)
                ).fetchone()[0],
            ),
        )
    ]
    return data


def check_recipient(db, user, recipient):
    if recipient == user.id:
        raise HTTPException(422, "请选择其他同事")
    row = db.execute("SELECT active FROM members WHERE id=?", (recipient,)).fetchone()
    if not row or not row["active"]:
        raise HTTPException(422, "成员不可用，请重新选择")


def create(db, user: Principal, body: m.NewLetter):
    fingerprint = digest(json.dumps(body.model_dump(), sort_keys=True))
    existing = db.execute(
        "SELECT * FROM letters WHERE sender=? AND client_id=?", (user.id, body.client_id)
    ).fetchone()
    if existing:
        if existing["original_digest"] != fingerprint:
            raise conflict()
        return detail(db, user, existing)
    check_recipient(db, user, body.recipient)
    at = now()
    row = db.execute(
        """INSERT INTO letters
           (id,sender,recipient,client_id,original_digest,topic,question,state,version,ttl,created,updated,expires)
           VALUES(?,?,?,?,?,?,?,'draft',1,?,?,?,?) RETURNING *""",
        (
            uid(),
            user.id,
            body.recipient,
            body.client_id,
            fingerprint,
            body.topic,
            body.question,
            body.ttl,
            at,
            at,
            at + body.ttl * 3600,
        ),
    ).fetchone()
    event(db, row, user.id, "prepare", at)
    return detail(db, user, row)


def edit(db, user, letter, body: m.EditLetter):
    user.human()
    row = lookup(db, user, letter)
    if row["sender"] != user.id or row["state"] != "draft" or row["version"] != body.version:
        raise conflict()
    check_recipient(db, user, body.recipient)
    at = now()
    row = db.execute(
        """UPDATE letters SET topic=?,question=?,recipient=?,version=version+1,updated=?,ttl=?,expires=?
           WHERE id=? RETURNING *""",
        (body.topic, body.question, body.recipient, at, body.ttl, at + body.ttl * 3600, letter),
    ).fetchone()
    event(db, row, user.id, "edit", at)
    return detail(db, user, row)


def reply(db, user, letter, body: m.Answer):
    row = lookup(db, user, letter)
    if user.id != row["recipient"]:
        raise HTTPException(403, "仅收件人可以起草答复")
    if row["state"] != "accepted" or row["version"] != body.version:
        raise conflict()
    previous = db.execute("SELECT version FROM replies WHERE letter=?", (letter,)).fetchone()
    if (previous[0] if previous else 0) != body.draft_version:
        raise conflict()
    db.execute(
        """INSERT INTO replies VALUES(?,?,?,1) ON CONFLICT(letter) DO UPDATE SET
           answer=excluded.answer,source=excluded.source,version=replies.version+1""",
        (letter, body.answer, body.source),
    )
    # Sender cannot infer draft text or even a change from their revision counter.
    alert(db, user.id)
    return detail(db, user, row)


def transition(db, user: Principal, letter, body: m.Action):
    user.human()
    row = lookup(db, user, letter)
    states, role, target = FLOW[body.action]
    if row[role] != user.id:
        raise HTTPException(403, "无权执行这一步")
    if row["version"] == body.version + 1 and row["state"] == target:
        # Repeating the same committed transition is a harmless retry.
        return detail(db, user, row)
    if row["version"] != body.version or row["state"] not in states:
        raise conflict()
    at = now()
    sent, accepted, expires = row["sent"], row["accepted"], row["expires"]
    answer, source = row["answer"], row["source"]
    if body.action == "publish":
        check_recipient(db, user, row["recipient"])
        sent, expires = at, at + row["ttl"] * 3600
    elif body.action == "accept":
        accepted = at
    elif body.action == "release":
        draft = db.execute(
            "SELECT * FROM replies WHERE letter=? AND version=?", (letter, body.draft_version)
        ).fetchone()
        if not draft:
            raise conflict()
        answer, source = draft["answer"], draft["source"]
    if target != "accepted":
        db.execute("DELETE FROM replies WHERE letter=?", (letter,))
    row = db.execute(
        """UPDATE letters SET state=?,version=version+1,updated=?,sent=?,accepted=?,expires=?,
           answer=?,source=? WHERE id=? RETURNING *""",
        (target, at, sent, accepted, expires, answer, source, letter),
    ).fetchone()
    event(db, row, user.id, body.action, at)
    return detail(db, user, row)


def cancel_active(db, member):
    at = now()
    rows = db.execute(
        """UPDATE letters SET state='cancelled',updated=?,version=version+1
           WHERE (sender=? OR recipient=?) AND state IN ('draft','open','accepted') RETURNING *""",
        (at, member, member),
    ).fetchall()
    for row in rows:
        db.execute("DELETE FROM replies WHERE letter=?", (row["id"],))
        event(db, row, None, "disable", at)
