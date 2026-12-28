"""Storage, enrollment bootstrap and versioned change notifications."""

import os
import secrets
import sqlite3
import time
from contextlib import contextmanager
from hashlib import sha256
from pathlib import Path

DB_VERSION = 3
SUPPORTED_VERSIONS = (1, 2, DB_VERSION)
EVERYONE = "*"
LEASE_SECONDS = 45


def now() -> int:
    return int(time.time())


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
    if db.execute(
        "UPDATE agents SET seen=0,lease=NULL WHERE seen>0 AND (lease IS NULL OR seen<=?)",
        (at - LEASE_SECONDS,),
    ).rowcount:
        alert(db, EVERYONE)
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

    def initialize(self):
        self.folder.mkdir(parents=True, exist_ok=True, mode=0o700)
        db = sqlite3.connect(self.path, timeout=5)
        try:
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version not in (0, *SUPPORTED_VERSIONS):
                raise RuntimeError("Unknown database version. Back up before upgrading.")
            db.execute("PRAGMA journal_mode=WAL")
            sql = Path(__file__).with_name("schema.sql").read_text(encoding="utf8")
            if version < DB_VERSION:
                # New databases and the additive v1/v2 migrations share one atomic script.
                db.executescript("BEGIN IMMEDIATE;\n" + sql + "\nCOMMIT;")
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

    def tick(self):
        with self.connect(write=True) as db:
            expire(db, now())
