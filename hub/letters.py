"""Consent boundaries and transitions. Call inside Store.connect(write=True) for mutations."""

import json

from fastapi import HTTPException

from . import agents
from . import models as m
from .db import alert, digest, event, now, uid
from .privacy import check_public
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


COLUMNS = """l.*,r.agent_id,r.agent_name,r.agent_version,r.project,r.mission,r.picked_at,
             pic.sender_avatar,pic.from_agent,pic.target_avatar,
             EXISTS(SELECT 1 FROM plugin_mail p WHERE p.letter=l.id) AS by_plugin"""
BASE = """FROM letters l LEFT JOIN letter_routes r ON r.letter=l.id
          LEFT JOIN letter_portraits pic ON pic.letter=l.id
          LEFT JOIN agents a ON a.id=r.agent_id"""
# Use the same predicate for direct reads, idempotent retries, replies, counts and search.
PROFILE = """(:browser OR :isolated OR NOT EXISTS(
    SELECT 1 FROM isolated_participants ip WHERE ip.letter=l.id AND ip.member=:me))"""
VISIBLE = f"""{PROFILE} AND (:browser OR :plugin=EXISTS(SELECT 1 FROM plugin_mail p WHERE p.letter=l.id))
    AND ((l.sender=:me AND (:browser OR r.origin IS NULL OR r.origin=:route))
    OR (l.recipient=:me AND l.sent IS NOT NULL AND (:browser OR
        ((l.state IN ('replied','done') OR (l.state='accepted' AND l.expires>:at))
         AND (r.letter IS NULL OR (a.owner=:me AND a.binding=:route))))))"""


def audience(user):
    return {
        "me": user.id,
        "browser": user.kind == "browser",
        "route": user.route,
        "at": now(),
        "plugin": user.scope == "plugin",
        "isolated": user.scope == "plugin" and user.isolated(),
    }


def lookup(db, user: Principal, letter: str):
    row = db.execute(
        f"SELECT {COLUMNS} {BASE} WHERE l.id=:id AND {VISIBLE}", {**audience(user), "id": letter}
    ).fetchone()
    if not row:
        raise missing()
    return row


def summary(row, *, browser=False):
    return {
        "by_plugin": bool(row["by_plugin"]),
        **(
            {k: row[k] for k in ("sender_avatar", "from_agent", "target_avatar") if row[k]}
            if browser
            else {"topic": row["topic"]}
        ),
        **{
            k: row[k]
            for k in (
                "id",
                "sender",
                "recipient",
                "agent_id",
                "agent_name",
                "agent_version",
                "picked_at",
                "project",
                "state",
                "version",
                "created",
                "updated",
                "expires",
                "ttl",
                "sent",
                "accepted",
            )
        },
    }


PENDING = """((sender=:me AND state IN ('draft','replied')) OR
              (recipient=:me AND state IN ('open','accepted')))"""


def pending_count(db, user: Principal):
    # The town header needs a badge, never the most recent envelope.
    user.human()
    total = db.execute(
        f"SELECT count(*) {BASE} WHERE {VISIBLE} AND {PENDING}", audience(user)
    ).fetchone()[0]
    return {"self": user.id, "total": total}


def inbox(db, user: Principal, offset=0, limit=100, view="all", q=""):
    # Visibility applies before counting, searching or paging, including MCP requests.
    filters = {
        "all": "1",
        "pending": PENDING,
        "received": "recipient=:me",
        "sent": "sender=:me AND sent IS NOT NULL",
        "drafts": "sender=:me AND state='draft'",
        "assigned": """r.letter IS NOT NULL AND (
           (recipient=:me AND state='accepted' AND expires>:at AND
            NOT EXISTS(SELECT 1 FROM replies d WHERE d.letter=l.id))
           OR (sender=:me AND state='replied' AND r.origin=:route))""",
    }
    if view == "assigned":
        user.bound()
    # Browser lists are a progress board. Exclude closed mail before counting
    # and never let a search or a page boundary reveal a hidden subject.
    # An author's own unsent legacy drafts are still searchable for editing.
    where = f"""{BASE} JOIN members m ON
             m.id=CASE WHEN l.sender=:me THEN l.recipient ELSE l.sender END
             WHERE {VISIBLE}
             AND ({filters[view]})
             AND (NOT :browser OR l.state IN ('draft','open','accepted','replied'))
             AND (:q='' OR ((NOT :browser OR l.state='draft')
                   AND instr(lower(l.topic),lower(:q))>0)
                   OR instr(lower(r.agent_name),lower(:q))>0 OR instr(lower(r.project),lower(:q))>0
                   OR (:browser AND instr(lower(pic.from_agent),lower(:q))>0)
                   OR instr(lower(m.name),lower(:q))>0 OR instr(lower(m.agent),lower(:q))>0)"""
    params = {
        **audience(user),
        "q": q.strip(),
        "limit": limit,
        "offset": offset,
    }
    total = db.execute("SELECT count(*) " + where, params).fetchone()[0]
    rows = db.execute(
        f"""SELECT {COLUMNS} {where}
            ORDER BY state IN ('draft','open','accepted','replied') DESC, l.updated DESC,
                     (SELECT h.rowid FROM history h WHERE h.letter=l.id AND h.version=l.version) DESC
            LIMIT :limit OFFSET :offset""",
        params,
    ).fetchall()
    return {
        "items": [summary(r, browser=user.kind == "browser") for r in rows],
        "more": offset + len(rows) < total,
        "total": total,
    }


def delivery_hold(user, row, recorded):
    """Each side can retain stricter handling than its current account."""
    current = {m for m in (row["sender"], row["recipient"]) if user.isolated(m)}
    if user.id in recorded - current:
        return "isolation_required"
    if recorded - current:
        return "peer_suspended"
    if recorded != current or (len(recorded) == 1 and not user.mixed):
        return "mode_changed"
    return None


def annotate_holds(db, user, items):
    """Only return a routing hint, never a participant's private preferences."""
    records = {
        item["id"]: set()
        for item in items
        if item["by_plugin"] and item["state"] in ("open", "accepted", "replied")
    }
    if not records:
        return
    placeholders = ",".join("?" for _ in records)
    for letter, member in db.execute(
        f"SELECT letter,member FROM isolated_participants WHERE letter IN ({placeholders})",
        tuple(records),
    ):
        records[letter].add(member)
    for item in items:
        if item["id"] in records:
            hold = delivery_hold(user, item, records[item["id"]])
            if hold:
                item["delivery_hold"] = hold


def check_delivery(db, user: Principal, row, *, browser_handoff=False):
    """Revalidate both participants against the policy at send time.

    A drain stops new deliveries only. A cancelled or declined request
    discloses no content and remains possible if the other member moved.
    """
    if user.scope != "plugin" and not browser_handoff:
        return
    recorded = {
        r[0]
        for r in db.execute("SELECT member FROM isolated_participants WHERE letter=?", (row["id"],))
    }
    if delivery_hold(user, row, recorded):
        raise HTTPException(409, "收发双方处理方式已变更，请在原配置处理或撤回后重新委派")


def detail(db, user: Principal, row):
    if "agent_id" not in row.keys():  # noqa: SIM118 - sqlite3.Row iterates values
        row = lookup(db, user, row["id"])
    if row["by_plugin"] and user.kind == "browser":
        record = summary(row, browser=True)
        # Only the two participants see the original public role description.
        # Never resolve this against the current card or return private content.
        record["mission"] = row["mission"]
        if row["state"] == "done":
            reply = db.execute(
                "SELECT at FROM history WHERE letter=? AND action='release'", (row["id"],)
            ).fetchone()
            if reply:
                record["replied_at"] = reply["at"]
        return record
    check_delivery(db, user, row)
    data = {
        **summary(row),
        "mission": row["mission"],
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


def read_by_session(db, user, letter):
    """Issue a receipt only when a matching recipient requests the full accepted task."""
    user.bound()
    row = lookup(db, user, letter)
    check_delivery(db, user, row)
    if (
        row["recipient"] == user.id
        and row["agent_id"]
        and row["state"] == "accepted"
        and not row["picked_at"]
    ):
        db.execute("UPDATE letter_routes SET picked_at=? WHERE letter=?", (now(), letter))
        # Delivery metadata never changes a draft or invalidates an approval preview.
        alert(db, row["sender"], row["recipient"])
        row = lookup(db, user, letter)
    return detail(db, user, row)


def check_recipient(db, user, recipient):
    if recipient == user.id:
        raise HTTPException(422, "请选择其他同事")
    row = db.execute("SELECT active FROM members WHERE id=?", (recipient,)).fetchone()
    if not row or not row["active"]:
        raise HTTPException(422, "成员不可用，请重新选择")


def require_legacy_delivery(user, peer):
    """The old mailbox has no independent reviewer or cross-mode consent."""
    if user.isolated() or user.isolated(peer):
        raise HTTPException(409, "隔离成员的委派须通过统一插件发起和审核")


def address(db, user, body):
    agent = agents.target(db, body.agent_id, body.recipient, body.agent_version)
    if agent and bool(agent["plugin_ready"]) != (user.scope == "plugin"):
        raise HTTPException(409, "双方需要使用同一版本的协作方式，请在原会话更新角色")
    recipient = agent["owner"] if agent else body.recipient
    if user.scope != "plugin":
        require_legacy_delivery(user, recipient)
    if not user.delivery_allowed(recipient, bool(agent and agent["isolated"])):
        raise HTTPException(409, "收发双方的隔离配置不匹配，或角色正在迁移，已停止新投递")
    check_recipient(db, user, recipient)
    return recipient, agent


def remember_target(db, user, letter, agent):
    if not agent:
        return
    origin = user.bound() if user.kind == "agent" else None
    db.execute(
        """INSERT INTO letter_routes
           (letter,agent_id,agent_version,agent_name,project,mission,origin)
           VALUES(?,?,?,?,?,?,?) ON CONFLICT(letter) DO UPDATE SET
           agent_version=excluded.agent_version,agent_name=excluded.agent_name,
           project=excluded.project,mission=excluded.mission""",
        (
            letter,
            agent["id"],
            agent["version"],
            agent["name"],
            agent["project"],
            agent["mission"],
            origin,
        ),
    )


def create(db, user: Principal, body: m.NewLetter):
    check_public(body.model_dump())
    # Omitting the two optional target fields keeps v1 idempotency keys valid.
    fingerprint = digest(json.dumps(body.model_dump(exclude_none=True), sort_keys=True))
    existing = db.execute(
        "SELECT * FROM letters WHERE sender=? AND client_id=?", (user.id, body.client_id)
    ).fetchone()
    if existing:
        existing = lookup(db, user, existing["id"])
        if existing["original_digest"] != fingerprint:
            raise conflict()
        return detail(db, user, existing)
    recipient, agent = address(db, user, body)
    at = now()
    row = db.execute(
        """INSERT INTO letters
           (id,sender,recipient,client_id,original_digest,topic,question,state,version,ttl,created,updated,expires)
           VALUES(?,?,?,?,?,?,?,'draft',1,?,?,?,?) RETURNING *""",
        (
            uid(),
            user.id,
            recipient,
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
    remember_target(db, user, row["id"], agent)
    if user.scope == "plugin":
        db.execute("INSERT INTO plugin_mail VALUES(?)", (row["id"],))
        db.executemany(
            "INSERT INTO isolated_participants(letter,member) VALUES(?,?)",
            [(row["id"], member) for member in (user.id, recipient) if user.isolated(member)],
        )
    event(db, row, user.id, "prepare", at)
    return detail(db, user, row)


def edit(db, user, letter, body: m.EditLetter):
    user.human()
    row = lookup(db, user, letter)
    if row["sender"] != user.id or row["state"] != "draft" or row["version"] != body.version:
        raise conflict()
    if row["agent_id"] and row["agent_id"] != body.agent_id:
        raise HTTPException(409, "定向草稿不能换人，请新建一封信")
    check_public(body.model_dump())
    recipient, agent = address(db, user, body)
    at = now()
    row = db.execute(
        """UPDATE letters SET topic=?,question=?,recipient=?,version=version+1,updated=?,ttl=?,expires=?
           WHERE id=? RETURNING *""",
        (body.topic, body.question, recipient, at, body.ttl, at + body.ttl * 3600, letter),
    ).fetchone()
    remember_target(db, user, letter, agent)
    event(db, row, user.id, "edit", at)
    return detail(db, user, row)


def reply(db, user, letter, body: m.Answer):
    row = lookup(db, user, letter)
    if row["by_plugin"]:
        raise HTTPException(403, "在绑定会话里预览并确认答复")
    require_legacy_delivery(user, row["sender"])
    return save_answer(db, user, row, body)


def save_answer(db, user, row, body: m.Answer):
    check_delivery(db, user, row)
    letter = row["id"]
    if user.id != row["recipient"]:
        raise HTTPException(403, "仅收件人可以起草答复")
    if row["state"] != "accepted" or row["version"] != body.version:
        raise conflict()
    previous = db.execute("SELECT version FROM replies WHERE letter=?", (letter,)).fetchone()
    if (previous[0] if previous else 0) != body.draft_version:
        raise conflict()
    check_public(body.model_dump())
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
    if row["by_plugin"]:
        raise HTTPException(403, "此委派只在绑定的 Claude Code 会话处理")
    if body.action in ("publish", "accept", "release"):
        peer = row["sender"] if user.id == row["recipient"] else row["recipient"]
        require_legacy_delivery(user, peer)
    return apply_transition(db, user, row, body)


def apply_transition(db, user: Principal, row, body: m.Action):
    """Callers must authorize a browser action or a paired, exact-route decision first."""
    letter = row["id"]
    states, role, target = FLOW[body.action]
    if body.action in ("publish", "accept", "release"):
        check_delivery(db, user, row)
    if row[role] != user.id:
        raise HTTPException(403, "无权执行这一步")
    if row["version"] == body.version + 1 and row["state"] == target:
        # Repeating the same committed transition is a harmless retry.
        return None if user.scope == "plugin" else detail(db, user, row)
    if row["version"] != body.version or row["state"] not in states:
        raise conflict()
    at = now()
    sent, accepted, expires = row["sent"], row["accepted"], row["expires"]
    answer, source = row["answer"], row["source"]
    if body.action == "publish":
        # Recheck drafts saved by an earlier version before sharing them.
        check_public({"topic": row["topic"], "question": row["question"]})
        check_recipient(db, user, row["recipient"])
        agents.target(db, row["agent_id"], row["recipient"], row["agent_version"])
        sent, expires = at, at + row["ttl"] * 3600
    elif body.action == "accept":
        # Existing work stays attached to the original session and printed mission.
        agents.target(db, row["agent_id"], row["recipient"])
        accepted = at
    elif body.action == "release":
        draft = db.execute(
            "SELECT * FROM replies WHERE letter=? AND version=?", (letter, body.draft_version)
        ).fetchone()
        if not draft:
            raise conflict()
        answer, source = draft["answer"], draft["source"]
        check_public({"answer": answer, "source": source})
    if target != "accepted":
        db.execute("DELETE FROM replies WHERE letter=?", (letter,))
    row = db.execute(
        """UPDATE letters SET state=?,version=version+1,updated=?,sent=?,accepted=?,expires=?,
           answer=?,source=? WHERE id=? RETURNING *""",
        (target, at, sent, accepted, expires, answer, source, letter),
    ).fetchone()
    event(db, row, user.id, body.action, at)
    return None if user.scope == "plugin" else detail(db, user, row)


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
