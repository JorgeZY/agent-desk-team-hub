"""Pair a personal client. Relay only confirmed, session-bound envelopes.

The plugin owns draft text, review codes, per-role notes and the local project locator.
This service enforces the two participants, route, versions and atomic delivery.
"""

import secrets
from contextlib import contextmanager
from typing import Annotated, Literal

from fastapi import APIRouter, HTTPException, Query, Request, Response
from pydantic import StringConstraints, model_validator

from . import agents, letters, modes
from . import models as m
from .db import EVERYONE, alert, digest, expire, now
from .desk import FEED_LIMIT, available_feed
from .marketplace import ARCHIVE_NAME, archive
from .security import PLUGIN_PROTOCOL, identify, issue, require_protocol

router = APIRouter()
PAIR_TTL = 300


@router.get("/plugin/marketplace.zip", response_class=Response)
def download(request: Request):
    with request.app.state.store.connect() as db:
        user = identify(request, db)
        user.human()
    return Response(
        archive(),
        media_type="application/zip",
        headers={
            "Content-Disposition": f'attachment; filename="{ARCHIVE_NAME}"',
            "Cache-Control": "private, no-store",
        },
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
    from_agent_id: m.ID | None = None
    from_agent_version: m.Version | None = None

    @model_validator(mode="after")
    def check_visitor(self):
        if (self.from_agent_id is None) != (self.from_agent_version is None):
            raise ValueError("the visiting Agent and its version must be specified together")
        return self


Stream = Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{16}$")]


class Screen(m.Model):
    stream: Stream
    listener: m.ID | None = None
    generation: m.ID | None = None


class Watch(m.Model):
    cursor: Annotated[str, StringConstraints(pattern=r"^(0|[a-f0-9]{32}\.[2-9])$")] | None = None


class Reply(m.Answer):
    stream: Stream | None = None
    listener: m.ID | None = None
    generation: m.ID | None = None
    role_version: m.Version | None = None
    draft: m.ID | None = None


class Decision(m.Model):
    stream: Stream | None = None
    version: m.Version
    role_version: m.Version | None = None
    action: Literal["accept", "decline", "cancel", "done"]


def remote(request):
    return request.client.host if request.client else "unknown"


@router.post("/pair/start")
def start(request: Request):
    require_protocol(request)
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
        return {"code": code, "claim": claim, "expires": until, "protocol": PLUGIN_PROTOCOL}


@router.post("/pair/approve")
def approve(request: Request, body: Approval):
    if body.with_topics and not body.with_desk:
        raise HTTPException(422, "请先选择连接 Agent Desk")
    with request.app.state.store.connect(write=True) as db:
        user = identify(request, db)
        user.human()
        request.app.state.limiter.check("approve", user.id, 10)
        if body.with_desk and user.isolated():
            raise HTTPException(403, "隔离配置不开放小屏配对，请仅连接插件")
        scope = 2 if body.with_topics else int(body.with_desk)
        approved = db.execute(
            """UPDATE pairing SET approved_by=?,with_desk=? WHERE code=?
               AND expires>? AND approved_by IS NULL RETURNING claim""",
            (user.credential, scope, digest(body.code), now()),
        ).fetchone()
        if not approved:
            raise HTTPException(404, "配对码无效、已使用或已过期")
        db.execute(
            "INSERT INTO pairing_policy(claim,member,epoch,isolated,scope) VALUES(?,?,?,?,?)",
            (approved["claim"], user.id, user.epoch, int(user.isolated()), scope),
        )
        return {"approved": True}


@router.post("/pair/claim")
def claim(request: Request, body: Exchange):
    require_protocol(request)
    request.app.state.limiter.check("claim", remote(request), 100)
    with request.app.state.store.connect(write=True) as db:
        row = db.execute(
            """SELECT p.*,c.member,c.kind,c.expires AS auth_until,m.active,
                      a.member AS approved_member,a.epoch,a.isolated,a.scope
               FROM pairing p LEFT JOIN credentials c ON c.id=p.approved_by
               LEFT JOIN pairing_policy a ON a.claim=p.claim
               LEFT JOIN members m ON m.id=c.member WHERE p.claim=? AND p.expires>?""",
            (digest(body.claim), now()),
        ).fetchone()
        if not row:
            raise HTTPException(404, "请重新配对")
        if not row["approved_by"]:
            return {"pending": True, "protocol": PLUGIN_PROTOCOL}
        if row["kind"] != "browser" or not row["active"] or row["auth_until"] <= now():
            raise HTTPException(403, "请重新登录并配对")
        member = row["member"]
        policy = modes.current(request.app.state, db, member)
        isolated = policy["mode"] == "isolated"
        if (
            row["approved_member"] != member
            or row["epoch"] != policy["epoch"]
            or row["isolated"] != isolated
            or row["scope"] != row["with_desk"]
            or (isolated and row["with_desk"])
        ):
            raise HTTPException(404, "权限已有变化，请重新配对")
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
        result = {"token": token, "member": member, "connection": key, "protocol": PLUGIN_PROTOCOL}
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
        JOIN plugin_mail p ON p.letter=l.id WHERE l.id=:id AND {letters.PROFILE} AND {where}""",
        {"id": letter, **letters.audience(user)},
    ).fetchone()
    if not row:
        raise letters.missing()
    return row


def screen_items(db, user, stream):
    """Mirror the current incoming six before filtering by route. No question text."""
    screen = db.execute(
        """SELECT c.id FROM connections x JOIN credentials c ON c.id=x.credential
           JOIN screen_topics t ON t.credential=c.id
           WHERE x.parent=? AND x.scope='screen' AND c.member=? AND c.expires>?""",
        (user.credential, user.id, now()),
    ).fetchone()
    if not screen or digest(screen["id"] + ":feed")[:16] != stream:
        raise HTTPException(403, "请核对同一插件的设备和详情授权")
    rows = db.execute(
        """WITH visible AS (
             SELECT l.id,l.sender,l.recipient,l.version,l.state,l.expires,r.agent_id,r.picked_at
             FROM letters l LEFT JOIN letter_routes r ON r.letter=l.id
             JOIN history h ON h.letter=l.id AND h.version=l.version
             WHERE l.recipient=:me AND l.sent IS NOT NULL
               AND NOT EXISTS (SELECT 1 FROM isolated_participants ip
                               WHERE ip.letter=l.id AND ip.member=:me)
             ORDER BY max(l.updated,coalesce(r.picked_at,0)) DESC,h.rowid DESC LIMIT :limit
           )
           SELECT v.*,a.version AS role_version,1 AS by_plugin FROM visible v JOIN agents a ON a.id=v.agent_id
           JOIN plugin_mail p ON p.letter=v.id
           WHERE a.owner=:me AND a.binding=:route AND NOT a.paused
             AND v.state IN ('open','accepted') AND v.expires>:at""",
        {**letters.audience(user), "limit": FEED_LIMIT},
    )
    return [
        {
            "id": r["id"],
            "agent": r["agent_id"],
            "key": digest(stream + r["id"])[:16],
            "version": r["version"],
            "role_version": r["role_version"],
            "stage": "working" if r["picked_at"] else r["state"],
            "expires": r["expires"],
        }
        for r in available_feed(db, user, rows)
    ]


def require_ordinary(user):
    # Signed reviewer operations use their own entry point and call the
    # internal letter functions. Do not grant the same rights to a raw token.
    if user.isolated():
        raise HTTPException(403, "隔离委派请使用独立审核终端")


@router.post("/plugin/desk")
def desk(request: Request, body: Screen):
    with connected(request) as (db, user):
        require_ordinary(user)
        items = screen_items(db, user, body.stream)
        if body.listener is None and body.generation is None:
            # Old listeners cannot safely hand over tickets or drafts.
            return {"items": [], "manual_only": True}
        request.app.state.handoffs.device(user, body)
        return {"items": items}


def check_screen(db, user, letter, stream, version):
    # Recheck inside the same transaction as the write. A previous projection
    # does not authorize a stale, paused, cancelled, hidden or re-paired row.
    if not any(
        row["id"] == letter and row["version"] == version for row in screen_items(db, user, stream)
    ):
        raise letters.conflict()


# Identical membership for manual progress and the unattended listener.
# A session can send without publishing a role. The addressee must own the
# actual target role. Other roles of the same member are isolated.
ROUTED = f"""{letters.PROFILE} AND l.sent IS NOT NULL AND ((l.sender=:me AND r.origin=:route) OR
            (l.recipient=:me AND a.owner=:me AND a.binding=:route))"""
WATCH_MAIL = """FROM letters l JOIN letter_routes r ON r.letter=l.id
                JOIN agents a ON a.id=r.agent_id JOIN plugin_mail p ON p.letter=l.id"""
NOTICES = {
    (False, "open"): "received",
    (False, "done"): "completed",
    (False, "cancelled"): "withdrawn",
    (False, "expired"): "incoming_expired",
    (True, "replied"): "answered",
    (True, "declined"): "declined",
    (True, "cancelled"): "closed",
    (True, "expired"): "outgoing_expired",
}


@router.post("/letters/alerts")
def alerts(request: Request, body: Watch):
    """Account-wide web badge and new actionable mail, without prefetching envelopes."""
    with request.app.state.store.connect() as db:
        user = identify(request, db)
        counts = letters.pending_count(db, user)
        # Unlike the plugin, a browser must never discover the id of a closed
        # letter through the cursor. Only advance it on an open question/reply.
        params = letters.audience(user)
        after = 0
        if body.cursor and body.cursor != "0":
            key, version = body.cursor.split(".")
            previous = db.execute(
                """SELECT h.rowid FROM history h JOIN letters l ON l.id=h.letter
                   JOIN plugin_mail p ON p.letter=l.id
                   WHERE l.id=:id AND h.version=:version AND
                   ((l.recipient=:me AND h.action='publish') OR
                    (l.sender=:me AND h.action='release'))""",
                {**params, "id": key, "version": int(version)},
            ).fetchone()
            if previous:
                after = previous[0]
        cursor = body.cursor if after else "0"
        notices = {}
        rows = db.execute(
            """SELECT l.id,l.version,l.state FROM letters l JOIN plugin_mail p ON p.letter=l.id
               JOIN history h ON h.letter=l.id AND h.version=l.version
               WHERE h.rowid>:after AND
                 ((l.recipient=:me AND l.state='open' AND l.expires>:at)
                  OR (l.sender=:me AND l.state='replied'))
               ORDER BY h.rowid""",
            {**params, "after": after},
        )
        for row in rows:
            cursor = f"{row['id']}.{row['version']}"
            if after or body.cursor == "0":
                kind = "received" if row["state"] == "open" else "answered"
                notices[kind] = notices.get(kind, 0) + 1
        return {**counts, "cursor": cursor, "notices": notices}


@router.post("/plugin/watch")
def watch(request: Request, body: Watch):
    """Read metadata in one snapshot. No lease, read receipt or global sequence number."""
    with request.app.state.store.connect() as db:
        user = identify(request, db)
        user.plugin()
        request.app.state.limiter.check("watch", user.id, 240)
        params = letters.audience(user)
        # History rowids order simultaneous changes. Only expose a pointer to
        # this session's own mail. Resolve old versions even after a later reply.
        after = 0 if body.cursor == "0" else None
        if body.cursor and body.cursor != "0":
            key, version = body.cursor.split(".")
            row = db.execute(
                f"""SELECT h.rowid {WATCH_MAIL} JOIN history h ON h.letter=l.id
                    WHERE {ROUTED} AND l.id=:id AND h.version=:version""",
                {**params, "id": key, "version": int(version)},
            ).fetchone()
            if row:
                after = row[0]
        cursor = body.cursor if after is not None else "0"
        notices = {}
        # Read only the latest state of each changed letter. A cancellation
        # that overtook an arrival must not also announce a new question.
        rows = db.execute(
            f"""SELECT l.id,l.version,l.state,l.sender=:me AS outgoing,h.actor
                {WATCH_MAIL} JOIN history h ON h.letter=l.id AND h.version=l.version
                WHERE {ROUTED} AND h.rowid>:after ORDER BY h.rowid""",
            {**params, "after": after or 0},
        )
        for row in rows:
            cursor = f"{row['id']}.{row['version']}"
            if row["actor"] == user.id:
                continue
            kind = NOTICES.get((bool(row["outgoing"]), row["state"]))
            # On first use (or after a database restore) report only actionable
            # inbox items. Do not replay the entire history of closed questions.
            if kind and (after is not None or kind in ("received", "answered")):
                notices[kind] = notices.get(kind, 0) + 1
        # A sender-only session can retire its listener after delivery. An
        # available role still needs to hear about its next incoming question.
        active = db.execute(
            f"""SELECT 1 FROM agents a JOIN plugin_agents p ON p.agent=a.id
                WHERE a.owner=:me AND a.binding=:route AND NOT a.paused
                UNION ALL SELECT 1 {WATCH_MAIL} WHERE {ROUTED} AND
                (l.state IN ('open','accepted') OR (l.recipient=:me AND l.state='replied'))
                LIMIT 1""",
            params,
        ).fetchone()
        return {"cursor": cursor, "notices": notices, "active": bool(active)}


@router.get("/plugin/inbox")
def inbox(
    request: Request,
    offset: int = Query(0, ge=0, le=1000000),
    view: Literal["pending", "progress"] = "pending",
):
    with connected(request) as (db, user):
        return inbox_view(db, user, offset, view)


def inbox_view(db, user, offset, view):
    pending = """((l.recipient=:me AND l.expires>:at AND l.state IN ('accepted','open'))
               OR (l.sender=:me AND l.state='replied'))"""
    rows = db.execute(
        f"""SELECT {letters.COLUMNS},m.name AS peer
        {letters.BASE} JOIN members m ON m.id=CASE WHEN l.sender=:me THEN l.recipient ELSE l.sender END
        JOIN plugin_mail p ON p.letter=l.id JOIN history h ON h.letter=l.id AND h.version=l.version
        WHERE {ROUTED} AND {pending if view == "pending" else "1"}
        ORDER BY max(l.updated,coalesce(r.picked_at,0)) DESC, h.rowid DESC LIMIT 26 OFFSET :offset""",
        {**letters.audience(user), "offset": offset},
    ).fetchall()
    items = []
    for row in rows[:25]:
        data = letters.summary(row)
        if row["recipient"] == user.id and not row["picked_at"]:
            data.pop("topic")  # A handoff acknowledgement is not a pickup.
        items.append(
            {
                **data,
                "peer": row["peer"],
                "direction": "sent" if row["sender"] == user.id else "received",
            }
        )
    letters.annotate_holds(db, user, items)
    return {"items": items, "more": len(rows) > 25}


@router.get("/plugin/{letter}/envelope")
def envelope(request: Request, letter: m.ID):
    with connected(request) as (db, user):
        return envelope_view(db, user, letter)


def envelope_view(db, user, letter):
    row = db.execute(
        f"""SELECT {letters.COLUMNS},m.name AS peer,a.version AS role_version {letters.BASE}
        JOIN plugin_mail p ON p.letter=l.id
        JOIN members m ON m.id=CASE WHEN l.sender=:me THEN l.recipient ELSE l.sender END
        WHERE l.id=:id AND {ROUTED}""",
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
    letters.annotate_holds(db, user, [result])
    if result.get("delivery_hold") and "accept" in actions:
        actions.remove("accept")
    if row["recipient"] == user.id:
        if not row["picked_at"]:
            result.pop("topic")
        result["role_version"] = row["role_version"]
    if user.isolated() or user.mixed:
        peer = row["sender"] if user.id == row["recipient"] else row["recipient"]
        result["peer_isolated"] = bool(
            db.execute(
                "SELECT 1 FROM isolated_participants WHERE member=? AND letter=?",
                (peer, letter),
            ).fetchone()
        )
    return {**result, "allowed": actions, "peer": row["peer"]}


def remember_portraits(db, user, letter, body):
    """Resolve both sprites from trusted profiles inside the send transaction."""
    name = None
    if body.from_agent_id:
        visitor = agents.target(db, body.from_agent_id, user.id, body.from_agent_version)
        if not visitor["plugin_ready"] or visitor["binding"] != user.bound():
            raise HTTPException(403, "仅可使用当前会话中自己的公开 Agent 形象")
        avatar, name = visitor["avatar"], visitor["name"]
    else:
        avatar = db.execute("SELECT avatar FROM members WHERE id=?", (user.id,)).fetchone()[0]
    db.execute(
        """INSERT INTO letter_portraits(letter,sender_avatar,from_agent,target_avatar)
           SELECT ?,?,?,avatar FROM agents WHERE id=?""",
        (letter, avatar, name, body.agent_id),
    )


@router.post("/plugin/send")
def send(request: Request, body: Send):
    with connected(request, write=True) as (db, user):
        require_ordinary(user)
        draft = letters.create(db, user, body)
        if draft["state"] != "draft":
            if draft["by_plugin"]:
                return letters.summary(routed(db, user, draft["id"], "sender"))
            raise letters.conflict()
        if draft["version"] != 1:
            raise letters.conflict()
        row = routed(db, user, draft["id"], "sender")
        remember_portraits(db, user, draft["id"], body)
        letters.apply_transition(db, user, row, m.Action(action="publish", version=1))
        return letters.summary(routed(db, user, row["id"], "sender"))


@router.post("/plugin/{letter}/decide")
def decide(request: Request, letter: m.ID, body: Decision):
    with connected(request, write=True) as (db, user):
        require_ordinary(user)
        role = "sender" if body.action in ("cancel", "done") else "recipient"
        row = routed(db, user, letter, role)
        if body.stream is not None:
            raise HTTPException(403, "触屏交办需要更新插件并重新授权")
        if body.action == "accept":
            if row["state"] != "open" or body.role_version is None:
                raise letters.conflict()
            agents.target(db, row["agent_id"], user.id, body.role_version)
        letters.apply_transition(db, user, row, m.Action(action=body.action, version=body.version))
        updated = routed(db, user, letter, role)
        if body.action == "accept":
            request.app.state.handoffs.accepted(db, user, updated)
        return {"id": letter, "state": updated["state"], "version": updated["version"]}


@router.post("/plugin/{letter}/reply")
def reply(request: Request, letter: m.ID, body: Reply):
    with connected(request, write=True) as (db, user):
        require_ordinary(user)
        row = routed(db, user, letter, "recipient")
        if body.stream is not None:
            check_screen(db, user, letter, body.stream, body.version)
            request.app.state.handoffs.device(user, body)
            if not body.role_version:
                raise letters.conflict()
        elif body.generation or body.listener:
            raise letters.conflict()
        agent = agents.target(db, row["agent_id"], user.id, body.role_version)
        if not row["picked_at"]:
            raise HTTPException(409, "请先在原会话读取任务")
        request.app.state.handoffs.check_reply(user, row, agent["version"], body)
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
