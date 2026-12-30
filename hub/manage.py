"""Container administration via the local console only."""

import argparse
import getpass
import os
import shutil
import sqlite3
import sys
import tempfile
from contextlib import closing
from datetime import UTC, datetime
from pathlib import Path

from .db import DB_VERSION, SUPPORTED_VERSIONS, Store
from .security import hash_password


def backup(store):
    stamp = datetime.now(UTC).strftime("%Y%m%d-%H%M%S-%f")
    folder = store.folder / "backups"
    folder.mkdir(exist_ok=True, mode=0o700)
    dest = folder / f"team-{stamp}.sqlite3"
    # A filesystem copy of the main database may miss the WAL.
    with closing(sqlite3.connect(store.path)) as live, closing(sqlite3.connect(dest)) as copy:
        live.backup(copy)
        if copy.execute("PRAGMA integrity_check").fetchone()[0] != "ok":
            raise RuntimeError("Backup integrity check failed")
    dest.chmod(0o600)
    return dest


def restore(store, stream):
    """Only accept a trusted Team Hub backup into a fresh, offline directory."""
    store.folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    if any(store.folder.iterdir()):
        raise SystemExit("Restore requires an empty data volume. Existing data was not modified.")
    with tempfile.NamedTemporaryFile(dir=store.folder, delete=False) as tmp:
        path = Path(tmp.name)
    try:
        with path.open("wb") as target:
            shutil.copyfileobj(stream, target)
        with closing(sqlite3.connect(path)) as db:
            db.execute("PRAGMA trusted_schema=OFF")
            db.execute("PRAGMA foreign_keys=ON")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if (
                version not in SUPPORTED_VERSIONS
                or db.execute("PRAGMA integrity_check").fetchone()[0] != "ok"
                or db.execute("PRAGMA foreign_key_check").fetchone()
            ):
                raise SystemExit("Backup is damaged or incompatible")
            tables = {
                row[0] for row in db.execute("SELECT name FROM sqlite_master WHERE type='table'")
            }
            required = {
                "members",
                "invites",
                "credentials",
                "letters",
                "replies",
                "history",
                "revisions",
            }
            if version >= 2:
                required.update(("agents", "letter_routes"))
            if version >= 3:
                required.update(("connections", "pairing", "plugin_mail", "plugin_agents"))
            if version >= 4:
                required.add("screen_topics")
            if version >= 5:
                required.add("letter_portraits")
            if version >= 6:
                required.update(("isolated_agents", "isolated_participants"))
            if version >= 7:
                required.update(("member_modes", "team_mode"))
            if version >= 8:
                required.update(("deployment", "pairing_policy"))
            if not required <= tables:
                raise SystemExit("Expected a Team Hub backup")
            # A backup must never resurrect a subsequently revoked login, token or invitation.
            with db:
                if version >= 2:
                    db.execute("UPDATE agents SET lease=NULL,seen=0")
                if version >= 3:
                    db.execute("DELETE FROM pairing")
                    db.execute("DELETE FROM connections")
                db.execute("DELETE FROM credentials")
                db.execute("DELETE FROM invites")
                if db.execute("PRAGMA foreign_key_check").fetchone():
                    raise SystemExit("Invalid references after clearing access grants")
            db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
        os.link(path, store.path)  # Atomic and refuses to overwrite an existing database.
    finally:
        path.unlink(missing_ok=True)


def reset(store, handle):
    password = getpass.getpass("New password (10–128 characters) ")
    if not 10 <= len(password) <= 128 or password != getpass.getpass("Repeat password "):
        raise SystemExit("Check password length or confirmation")
    encoded = hash_password(password)
    with store.connect(write=True) as db:
        row = db.execute(
            "UPDATE members SET password=? WHERE handle=? AND active=1 RETURNING id",
            (encoded, handle),
        ).fetchone()
        if not row:
            raise SystemExit("Unknown or disabled account")
        db.execute("DELETE FROM credentials WHERE member=?", (row["id"],))
    print("Password changed. All sessions and personal tokens revoked.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    actions = parser.add_subparsers(dest="command", required=True)
    actions.add_parser("bootstrap")
    actions.add_parser("backup")
    actions.add_parser("restore")
    actions.add_parser("reset-password").add_argument("handle")
    args = parser.parse_args()
    os.umask(0o077)
    store = Store()
    if args.command == "bootstrap":
        # Only the service factory knows which participants were protected
        # in a pre-v6 trial. A console lookup must not choose a policy for it.
        if store.path.exists():
            with store.connect() as db:
                if db.execute("PRAGMA user_version").fetchone()[0] not in (0, DB_VERSION):
                    raise SystemExit(
                        "请先使用原服务入口和原成员范围启动 Hub 完成升级，再查询建镇码"
                    )
        store.initialize()
        if store.bootstrap.is_file():
            print(store.bootstrap.read_text(encoding="utf8"))
        else:
            print("Already initialized. Sign in with the existing administrator.", file=sys.stderr)
    elif args.command == "restore":
        if sys.stdin.isatty():
            raise SystemExit("Pass a trusted SQLite backup on stdin with -T")
        restore(store, sys.stdin.buffer)
        print("Restored. Sign in again and reissue invitations and tokens.")
    elif not store.path.exists():
        raise SystemExit("No Team Hub database found")
    elif args.command == "backup":
        print(backup(store))
    else:
        reset(store, args.handle)


if __name__ == "__main__":
    main()
