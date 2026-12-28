"""Read-only team projection for a paired Agent Desk or an authenticated preview."""

import json

from .security import Principal

MAX_BYTES = 2048
SLOT_LIMIT = 3
KINDS = {"draft": "send", "open": "accept", "accepted": "reply", "replied": "review"}


def preview(db, user: Principal) -> dict:
    if user.scope != "screen":
        user.human()
    owner = db.execute("SELECT avatar,agent FROM members WHERE id=?", (user.id,)).fetchone()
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
        "owner": {"agent": owner["agent"][:10], "avatar": owner["avatar"]},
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
    payload = {"team": team}
    if (
        len(json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode("utf8"))
        > MAX_BYTES
    ):
        raise RuntimeError("Team preview exceeds its separate byte budget")
    return payload
