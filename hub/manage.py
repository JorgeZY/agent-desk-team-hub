"""Container administration via the local console only."""

import argparse
import getpass
import os
import sqlite3
import sys
from contextlib import closing
from datetime import UTC, datetime

from .db import Store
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
    actions.add_parser("reset-password").add_argument("handle")
    args = parser.parse_args()
    os.umask(0o077)
    store = Store()
    if args.command == "bootstrap":
        store.initialize()
        if store.bootstrap.is_file():
            print(store.bootstrap.read_text(encoding="utf8"))
        else:
            print("Already initialized. Sign in with the existing administrator.", file=sys.stderr)
    elif not store.path.exists():
        raise SystemExit("No Team Hub database found")
    elif args.command == "backup":
        print(backup(store))
    else:
        reset(store, args.handle)


if __name__ == "__main__":
    main()
