"""Two bounded, read-only projections. Only an explicitly authorized Desk receives titles."""

import json

from .db import digest
from .security import Principal

MAX_BYTES = 2048
SLOT_LIMIT = 3
FEED_LIMIT = 6
FEED_BYTES = 12288
DETAIL_BYTES = 24576
KINDS = {"draft": "send", "open": "accept", "accepted": "reply", "replied": "review"}


def questions(db, user, details):
    # A short-lived display identity prevents false alerts when a Desk is re-paired.
    # The snapshot has no raw member, route, session, project or letter identifiers.
    stream = digest(user.credential + ":feed")[:16]
    feed = {"stream": stream}
    for direction, mine, peer in (("in", "recipient", "sender"), ("out", "sender", "recipient")):
        rows = db.execute(
            f"""SELECT l.id,l.topic,l.state,m.name,r.agent_name,r.picked_at,r.mission,
                       coalesce(a.avatar,m.avatar) AS avatar,
                       max(l.updated,coalesce(r.picked_at,0)) AS changed
                FROM letters l JOIN members m ON m.id=l.{peer}
                LEFT JOIN letter_routes r ON r.letter=l.id
                LEFT JOIN agents a ON a.id=r.agent_id
                JOIN history h ON h.letter=l.id AND h.version=l.version
                WHERE l.{mine}=? AND l.sent IS NOT NULL
                ORDER BY changed DESC,h.rowid DESC LIMIT ?""",
            (user.id, FEED_LIMIT),
        )
        feed[direction] = [
            {
                "key": digest(stream + r["id"])[:16],
                "peer": r["name"],
                "agent": r["agent_name"] or "",
                "avatar": r["avatar"],
                "topic": r["topic"],
                # Public job summary at the time of the question, never local instructions.
                **({"mission": r["mission"]} if details and r["mission"] else {}),
                "stage": "working" if r["state"] == "accepted" and r["picked_at"] else r["state"],
            }
            for r in rows
        ]
    # Keep a single durable event cursor. Closing a question or removing it from the
    # visible window must not make an older question look like a new notification.
    latest = db.execute(
        """SELECT h.letter FROM history h JOIN letters l ON l.id=h.letter
           WHERE (h.action='publish' AND l.recipient=?) OR (h.action='release' AND l.sender=?)
           ORDER BY h.rowid DESC LIMIT 1""",
        (user.id, user.id),
    ).fetchone()
    feed["notice"] = digest(stream + latest["letter"])[:16] if latest else ""
    return feed


def preview(db, user: Principal, *, feed=False, details=False) -> dict:
    if user.scope != "screen":
        user.human()
    owner = db.execute("SELECT avatar,agent,name FROM members WHERE id=?", (user.id,)).fetchone()
    rows = db.execute(
        """SELECT l.state,m.name,coalesce(a.avatar,m.avatar) AS avatar,r.agent_name,
                  count(*) OVER () AS total FROM letters l
           LEFT JOIN letter_routes r ON r.letter=l.id
           LEFT JOIN agents a ON a.id=r.agent_id
           JOIN members m ON m.id=CASE WHEN l.sender=? THEN l.recipient ELSE l.sender END
           WHERE (l.sender=? AND l.state IN ('draft','replied'))
              OR (l.recipient=? AND l.state IN ('open','accepted'))
           ORDER BY l.updated DESC,
                    (SELECT h.rowid FROM history h WHERE h.letter=l.id AND h.version=l.version) DESC
           LIMIT ?""",
        (user.id, user.id, user.id, SLOT_LIMIT),
    ).fetchall()
    # Build from an allowlist. Never forward letter records or a local bridge snapshot.
    team = {
        "v": 1,
        "owner": {"agent": (owner["agent"] or owner["name"])[:10], "avatar": owner["avatar"]},
        "pending": min(rows[0]["total"], 9999) if rows else 0,
        "slots": [
            {
                "kind": KINDS[r["state"]],
                "peer": r["name"][:10],
                "avatar": r["avatar"],
                **({"agent": r["agent_name"][:10]} if r["agent_name"] else {}),
            }
            for r in rows
        ],
    }
    if (
        feed
        and user.scope == "screen"
        and db.execute(
            "SELECT 1 FROM screen_topics WHERE credential=?", (user.credential,)
        ).fetchone()
    ):
        team["feed"] = questions(db, user, details)
    payload = {"team": team}
    if len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf8")) > (
        (DETAIL_BYTES if details else FEED_BYTES) if "feed" in team else MAX_BYTES
    ):
        raise RuntimeError("Team preview exceeds its separate byte budget")
    return payload
