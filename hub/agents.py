"""Session-bound directory. Public cards never contain session proofs or credentials."""

import json

from fastapi import HTTPException

from . import models as m
from .db import EVERYONE, LEASE_SECONDS, alert, digest, now, uid
from .security import Principal


def conflict():
    return HTTPException(409, "Agent 名片已变更或暂停接单，请重新选择并核对")


def card(row, user):
    return {
        "agent_id": row["id"],
        "owner": row["owner"],
        "owner_name": row["owner_name"],
        "name": row["name"],
        "mission": row["mission"],
        "skills": json.loads(row["skills"]),
        "avatar": row["avatar"],
        "project": row["project"],
        "version": row["version"],
        "paused": bool(row["paused"]),
        "online": bool(row["lease"] and row["seen"] > now() - LEASE_SECONDS),
        "here": user.id == row["owner"] and user.route == row["binding"],
    }


SELECT = """SELECT a.*,m.name AS owner_name FROM agents a
            JOIN members m ON m.id=a.owner AND m.active=1"""


def directory(db, user, keyword="", mine=False):
    cards = []
    q = keyword.casefold().strip()
    for row in db.execute(
        SELECT
        + """ WHERE (a.owner=? OR (NOT a.paused AND NOT ?))
                     ORDER BY a.created,a.rowid""",
        (user.id, mine),
    ):
        item = card(row, user)
        text = " ".join(
            [item["name"], item["owner_name"], item["mission"], item["project"], *item["skills"]]
        )
        if q in text.casefold():
            cards.append(item)
    return {"self": user.id, "agents": cards}


def values(body, avatar):
    return (
        body.name,
        body.name.casefold(),
        body.mission,
        json.dumps(body.skills),
        body.project,
        body.avatar or avatar,
    )


def create(db, user: Principal, body: m.Agent):
    route = user.bound()
    self_avatar = db.execute("SELECT avatar FROM members WHERE id=?", (user.id,)).fetchone()[0]
    fields = values(body, self_avatar)
    found = db.execute(
        SELECT + " WHERE a.owner=? AND a.name_key=?", (user.id, body.name.casefold())
    ).fetchone()
    if found:
        old = tuple(
            found[k] for k in ("name", "name_key", "mission", "skills", "project", "avatar")
        )
        if found["binding"] != route or old != values(body, found["avatar"]):
            raise HTTPException(409, "该名称已被你的其他角色使用，请换名或在原会话修改")
        return card(found, user)
    if db.execute("SELECT count(*) FROM agents WHERE owner=?", (user.id,)).fetchone()[0] >= 32:
        raise HTTPException(409, "每人最多可创建 32 个项目角色")
    at, agent_id = now(), uid()
    db.execute(
        """INSERT INTO agents
           (id,owner,binding,name,name_key,mission,skills,project,avatar,created,seen,lease)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (agent_id, user.id, route, *fields, at, at, user.credential),
    )
    alert(db, EVERYONE)
    return card(db.execute(SELECT + " WHERE a.id=?", (agent_id,)).fetchone(), user)


def edit(db, user, agent_id, body: m.EditAgent):
    row = db.execute(SELECT + " WHERE a.id=? AND a.owner=?", (agent_id, user.id)).fetchone()
    if not row or user.kind != "browser" and row["binding"] != user.route:
        raise HTTPException(404, "无权编辑此 Agent")
    if row["version"] != body.version:
        raise conflict()
    if db.execute(
        "SELECT 1 FROM agents WHERE owner=? AND name_key=? AND id<>?",
        (user.id, body.name.casefold(), agent_id),
    ).fetchone():
        raise HTTPException(409, "你已有同名 Agent")
    db.execute(
        """UPDATE agents SET name=?,name_key=?,mission=?,skills=?,project=?,avatar=?,
           paused=?,version=version+1 WHERE id=?""",
        (*values(body, row["avatar"]), body.paused, agent_id),
    )
    alert(db, EVERYONE)
    return card(db.execute(SELECT + " WHERE a.id=?", (agent_id,)).fetchone(), user)


def target(db, agent_id, recipient, version=None):
    if not agent_id:
        return None
    row = db.execute(SELECT + " WHERE a.id=?", (agent_id,)).fetchone()
    if not row or recipient and recipient != row["owner"]:
        raise HTTPException(422, "Agent 与收件人不匹配或已不可用")
    if row["paused"] or version and row["version"] != version:
        raise conflict()
    return row


def pulse(db, user):
    """Renew only the calling session. Return an aggregate, never team-supplied text."""
    binding = user.bound()
    at = now()
    rows = db.execute(
        "SELECT seen,lease FROM agents WHERE owner=? AND binding=?", (user.id, binding)
    ).fetchall()
    if rows:
        db.execute(
            "UPDATE agents SET seen=?,lease=? WHERE owner=? AND binding=?",
            (at, user.credential, user.id, binding),
        )
        if any(not r["lease"] or r["seen"] <= at - LEASE_SECONDS for r in rows):
            alert(db, EVERYONE)
    head = db.execute(
        """SELECT count(*) OVER () AS pending,l.id FROM letter_routes r JOIN letters l ON l.id=r.letter
           JOIN agents a ON a.id=r.agent_id
           LEFT JOIN replies d ON d.letter=l.id
           WHERE (l.recipient=? AND a.binding=? AND l.state='accepted' AND d.letter IS NULL)
              OR (l.sender=? AND r.origin=? AND l.state='replied')
           ORDER BY (SELECT h.rowid FROM history h WHERE h.letter=l.id AND h.version=l.version) DESC
           LIMIT 1""",
        (user.id, binding, user.id, binding),
    ).fetchone()
    if not head:
        return {"bound": len(rows), "pending": 0}
    return {"bound": len(rows), "pending": head["pending"], "stamp": digest(head["id"])}
