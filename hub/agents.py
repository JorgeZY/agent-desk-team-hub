"""Session-bound directory. Public cards never contain session proofs or credentials."""

import json
import secrets

from fastapi import HTTPException

from . import models as m
from .db import EVERYONE, LEASE_SECONDS, alert, digest, now, uid
from .privacy import check_public
from .security import Principal


def conflict():
    return HTTPException(409, "Agent 名片已变更或已暂停，请重新选择并核对")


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
        **(
            {"online": bool(row["lease"] and row["seen"] > now() - LEASE_SECONDS)}
            if user.kind == "agent" and not user.scope
            else {}
        ),
        "here": user.id == row["owner"] and user.route == row["binding"],
        "plugin_ready": bool(row["plugin_ready"]),
        **(
            {"isolated": bool(row["isolated"])}
            if user.isolated() or user.mixed or row["isolated"]
            else {}
        ),
    }


SELECT = """SELECT a.*,m.name AS owner_name,
            EXISTS(SELECT 1 FROM isolated_agents ia WHERE ia.agent=a.id) AS isolated,
            EXISTS(SELECT 1 FROM plugin_agents pa WHERE pa.agent=a.id) AS plugin_ready FROM agents a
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
        if row["owner"] != user.id and not user.delivery_allowed(
            row["owner"], bool(row["isolated"])
        ):
            continue
        text = " ".join(
            [item["name"], item["owner_name"], item["mission"], item["project"], *item["skills"]]
        )
        if q in text.casefold():
            cards.append(item)
    return {"self": user.id, "agents": cards}


def values(body, avatar):
    check_public(body.model_dump())
    return (
        body.name,
        body.name.casefold(),
        body.mission,
        json.dumps(body.skills),
        body.project,
        body.avatar or avatar,
    )


def published(db, user, agent_id):
    if user.scope == "plugin":
        db.execute("INSERT OR IGNORE INTO plugin_agents VALUES(?)", (agent_id,))
        if user.isolated():
            db.execute("INSERT OR IGNORE INTO isolated_agents VALUES(?)", (agent_id,))
    alert(db, EVERYONE)
    return card(db.execute(SELECT + " WHERE a.id=?", (agent_id,)).fetchone(), user)


def create(db, user: Principal, body: m.Agent):
    route = user.bound()
    found = db.execute(
        SELECT + " WHERE a.owner=? AND a.name_key=?", (user.id, body.name.casefold())
    ).fetchone()
    if found:
        old = tuple(
            found[k] for k in ("name", "name_key", "mission", "skills", "project", "avatar")
        )
        if found["binding"] != route or old != values(body, found["avatar"]):
            raise HTTPException(409, "该名称已被你的其他角色使用，请换名或在原会话修改")
        if found["isolated"] and not user.isolated():
            raise conflict()
        if user.scope == "plugin" and (
            not found["plugin_ready"] or user.isolated() and not found["isolated"]
        ):
            return published(db, user, found["id"])
        return card(found, user)
    if db.execute("SELECT count(*) FROM agents WHERE owner=?", (user.id,)).fetchone()[0] >= 32:
        raise HTTPException(409, "每人最多可创建 32 个项目角色")
    at, agent_id = now(), uid()
    # The plugin rolls its own portrait locally. Older clients can also omit one.
    presets = {"fox", "raccoon", "chick", "snow", "panda", "mint"}
    taken = {
        row[0]
        for row in db.execute(
            "SELECT avatar FROM agents WHERE owner=? UNION SELECT avatar FROM members WHERE id=?",
            (user.id, user.id),
        )
    }
    fields = values(body, secrets.choice(sorted(presets - taken or presets)))
    db.execute(
        """INSERT INTO agents
           (id,owner,binding,name,name_key,mission,skills,project,avatar,created,seen,lease)
           VALUES (?,?,?,?,?,?,?,?,?,?,?,?)""",
        (agent_id, user.id, route, *fields, at, at, user.credential),
    )
    return published(db, user, agent_id)


def edit(db, user, agent_id, body: m.EditAgent):
    row = db.execute(SELECT + " WHERE a.id=? AND a.owner=?", (agent_id, user.id)).fetchone()
    if not row or user.kind != "browser" and row["binding"] != user.route:
        raise HTTPException(404, "无权编辑此 Agent")
    if row["plugin_ready"] and user.scope != "plugin":
        raise HTTPException(403, "请在角色原会话使用 /hub:agent 修改")
    if row["isolated"] and not user.isolated():
        raise conflict()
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
    return published(db, user, agent_id)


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
    plugin = user.scope == "plugin"
    where = """owner=? AND binding=? AND
               EXISTS(SELECT 1 FROM plugin_agents pa WHERE pa.agent=agents.id)=?"""
    args = (user.id, binding, plugin)
    rows = db.execute("SELECT seen,lease FROM agents WHERE " + where, args).fetchall()
    if rows:
        db.execute(
            "UPDATE agents SET seen=?,lease=? WHERE " + where,
            (at, user.credential, *args),
        )
    head = db.execute(
        """SELECT count(*) OVER () AS pending,l.id FROM letter_routes r JOIN letters l ON l.id=r.letter
           JOIN agents a ON a.id=r.agent_id
           LEFT JOIN replies d ON d.letter=l.id
           WHERE EXISTS(SELECT 1 FROM plugin_mail p WHERE p.letter=l.id)=?
           AND ((l.recipient=? AND a.binding=? AND d.letter IS NULL AND
                   (l.state='accepted' OR (? AND l.state='open')))
              OR (l.sender=? AND r.origin=? AND l.state='replied'))
           ORDER BY (SELECT h.rowid FROM history h WHERE h.letter=l.id AND h.version=l.version) DESC
           LIMIT 1""",
        (plugin, user.id, binding, plugin, user.id, binding),
    ).fetchone()
    if not head:
        return {"bound": len(rows), "pending": 0}
    return {"bound": len(rows), "pending": head["pending"], "stamp": digest(head["id"])}
