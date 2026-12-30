"""Storage, enrollment bootstrap and versioned change notifications."""

import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

DB_VERSION = 8
SUPPORTED_VERSIONS = (1, 2, 3, 4, 5, 6, 7, DB_VERSION)
EVERYONE = "*"
LEASE_SECONDS = 45


def now() -> int:
    return int(time.time())


def revoke_pending_access(db, items):
    """Remove device details and unclaimed pairings, keeping established connections."""
    db.executemany(
        """DELETE FROM screen_topics WHERE credential IN
           (SELECT id FROM credentials WHERE member=?)""",
        items,
    )
    db.executemany(
        "DELETE FROM pairing WHERE approved_by IN (SELECT id FROM credentials WHERE member=?)",
        items,
    )


def protect_work(db, items):
    """Upgrade the specified side of active plugin mail, never its addresses."""
    db.executemany(
        """INSERT OR IGNORE INTO isolated_agents(agent)
           SELECT p.agent FROM plugin_agents p JOIN agents a ON a.id=p.agent WHERE a.owner=?""",
        items,
    )
    db.executemany(
        """INSERT OR IGNORE INTO isolated_participants(letter,member)
           SELECT l.id,? FROM letters l JOIN plugin_mail p ON p.letter=l.id
           WHERE (l.sender=? OR l.recipient=?) AND l.state IN ('open','accepted','replied')""",
        [(member, member, member) for (member,) in items],
    )


def uid() -> str:
    return secrets.token_hex(16)


def digest(value: str) -> str:
    return sha256(value.encode("utf8")).hexdigest()


def alert(db, *audiences: str) -> None:
    db.executemany(
        "INSERT INTO revisions VALUES (?,1) ON CONFLICT(audience) DO UPDATE SET counter=counter+1",
        [(a,) for a in set(audiences)],
    )


def event(db, row, actor, action: str, at: int) -> None:
    db.execute(
        "INSERT INTO history VALUES (?,?,?,?,?)",
        (row["id"], row["version"], actor, action, at),
    )
    alert(db, row["sender"], *([row["recipient"]] if row["sent"] else []))


def expire(db, at: int) -> None:
    rows = db.execute(
        """UPDATE letters SET state='expired',updated=?,version=version+1
           WHERE state IN ('draft','open','accepted') AND expires<=? RETURNING *""",
        (at, at),
    ).fetchall()
    for row in rows:
        db.execute("DELETE FROM replies WHERE letter=?", (row["id"],))
        event(db, row, None, "expire", at)
    db.execute("DELETE FROM credentials WHERE expires<=?", (at,))
    db.execute(
        "UPDATE agents SET seen=0,lease=NULL WHERE seen>0 AND (lease IS NULL OR seen<=?)",
        (at - LEASE_SECONDS,),
    )
    db.execute("DELETE FROM invites WHERE expires<=?", (at,))
    db.execute("DELETE FROM pairing WHERE expires<=?", (at,))


class Store:
    def __init__(self, folder: Path | None = None):
        self.folder = folder or Path(os.environ.get("HUB_DATA", "data"))
        self.path = self.folder / "hub.sqlite3"
        self.bootstrap = self.folder / "first-run.txt"

    @contextmanager
    def connect(self, *, write=False):
        db = sqlite3.connect(self.path, timeout=5, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def initialize(self, *, legacy_protected: frozenset[str] | None = frozenset()):
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        db = sqlite3.connect(self.path, timeout=5)
        try:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, *SUPPORTED_VERSIONS):
                raise RuntimeError("Unknown database version. Back up before upgrading.")
            db.execute("PRAGMA journal_mode=WAL")
            sql = Path(__file__).with_name("schema.sql").read_text(encoding="utf8")
            if version < DB_VERSION:
                # Fresh databases and upgrades share the same atomic, additive script.
                with db:
                    db.executescript("BEGIN IMMEDIATE;\n" + sql)
                    if version and version < 6 and legacy_protected != frozenset():
                        # The v5 trial stored no isolation labels. Import mail
                        # under the original service selection in the same
                        # transaction. Never make a legacy role deliverable.
                        for role in ("sender", "recipient"):
                            query = f"""INSERT OR IGNORE INTO isolated_participants(letter,member)
                                    SELECT l.id,l.{role} FROM plugin_mail p
                                    JOIN letters l ON l.id=p.letter"""
                            if legacy_protected is None:
                                db.execute(query)
                            else:
                                db.executemany(
                                    query + f" WHERE l.{role}=?", [(m,) for m in legacy_protected]
                                )
                    if 0 < version <= 6:
                        # A v6 trial did not store the selected members separately.
                        # Carry forward evidence of protected work. Never convert
                        # an existing isolated mailbox to ordinary on upgrade.
                        db.execute(
                            """INSERT OR IGNORE INTO member_modes(member,isolated)
                               SELECT a.owner,1 FROM agents a JOIN isolated_agents i ON i.agent=a.id
                               UNION SELECT member,1 FROM isolated_participants"""
                        )
                        if legacy_protected is None:
                            db.execute(
                                "INSERT OR IGNORE INTO member_modes(member,isolated) SELECT id,1 FROM members"
                            )
                        elif legacy_protected:
                            db.executemany(
                                """INSERT OR IGNORE INTO member_modes(member,isolated)
                                   SELECT id,1 FROM members WHERE id=?""",
                                [(member,) for member in legacy_protected],
                            )
                        if version == 6:
                            # A member could have both a trial role and an older
                            # ordinary role under the previous two installations.
                            # Keep the original bindings and invalidate only
                            # previews whose displayed delivery mode changes.
                            db.execute(
                                """UPDATE agents SET version=version+1,lease=NULL,seen=0
                                   WHERE owner IN (SELECT member FROM member_modes WHERE isolated)
                                   AND id IN (SELECT agent FROM plugin_agents)
                                   AND id NOT IN (SELECT agent FROM isolated_agents)"""
                            )
                            items = db.execute(
                                "SELECT member FROM member_modes WHERE isolated"
                            ).fetchall()
                            protect_work(db, items)
                            revoke_pending_access(db, items)
        finally:
            db.close()
        with self.connect(write=True) as db:
            if db.execute("SELECT id FROM members LIMIT 1").fetchone():
                self.bootstrap.unlink(missing_ok=True)
            elif not self.bootstrap.exists():
                # Installation code is never logged, served over HTTP or stored in Git.
                with self.bootstrap.open("x", encoding="utf8") as f:
                    f.write("setup_" + secrets.token_urlsafe(24))
                self.bootstrap.chmod(0o600)
            expire(db, now())

    def tick(self, cleanup=None):
        with self.connect(write=True) as db:
            at = now()
            expire(db, at)
            if cleanup:
                cleanup(db, at)
