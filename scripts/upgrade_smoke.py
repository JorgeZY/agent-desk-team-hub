"""Prove a previous-version Compose upgrade and a snapshot rollback in isolated volumes."""

import argparse
import json
import secrets
import tempfile
from pathlib import Path

from compose_smoke import Person, isolated


def upgrade(old_image):
    with tempfile.TemporaryDirectory() as temp, isolated() as demo:
        override = Path(temp) / "old.json"
        override.write_text(
            json.dumps({"services": {"hub": {"image": old_image}}}), encoding="utf8"
        )
        old = ("-f", str(override))
        up = ("up", "--no-build", "-d", "--wait", "--wait-timeout", "90")
        demo.compose(*old, *up)
        code = demo.compose(
            *old, "exec", "-T", "hub", "python", "-m", "hub.manage", "bootstrap", capture=True
        )
        pw = secrets.token_urlsafe(20)

        def join(who, invite):
            client = Person(demo.port)
            client.me = client.call(
                "join",
                data={
                    "handle": who,
                    "password": pw,
                    "code": invite,
                    "name": who,
                    "role": "演练",
                    "agent": "小雪",
                    "avatar": "snow",
                    "skills": ["测试"],
                },
            )
            return client

        a = join("test-a", code)
        b = join("test-b", a.call("invites", data={"count": 1})[0]["code"])
        token = b.call("tokens", data={"label": "test only"})["token"]
        body = {
            "recipient": b.me["id"],
            "client_id": secrets.token_hex(16),
            "topic": "旧版信件",
            "question": "保留历史记录",
        }
        draft = a.call("letters", data=body)
        path = "letters/" + draft["id"]
        a.call(path + "/actions", data={"action": "publish", "version": 1})
        b.call(path + "/actions", data={"action": "accept", "version": 2})
        b.call(
            path + "/reply",
            method="PUT",
            data={"answer": "旧版草稿", "version": 3, "draft_version": 0},
        )
        backup = demo.compose(
            *old, "exec", "-T", "hub", "python", "-m", "hub.manage", "backup", capture=True
        )
        snapshot = Path(temp) / "original.sqlite3"
        demo.compose(*old, "cp", "hub:" + backup, str(snapshot))
        demo.compose(*up, "--force-recreate")
        assert a.call("agents")["agents"] == []
        assert a.call("letters", data=body)["id"] == draft["id"]
        assert b.call(path)["draft"]["answer"] == "旧版草稿"
        assert "draft" not in a.call(path)
        mcp = Person(demo.port, token)
        assert mcp.call(path)["draft"]["version"] == 1
        card = mcp.call(
            "agents", data={"name": "新角色", "mission": "核对资料", "skills": ["核对"]}
        )
        assert card["here"]
        b.call(path + "/actions", data={"action": "release", "version": 3, "draft_version": 1})
        assert a.call(path)["answer"] == "旧版草稿"
        print(
            "PASS existing volume upgraded with old cookies, token, draft, history and idempotency key",
            flush=True,
        )
        with isolated() as rollback:
            with snapshot.open("rb") as source:
                rollback.compose(
                    *old,
                    "run",
                    "--rm",
                    "--no-deps",
                    "-T",
                    "hub",
                    "python",
                    "-m",
                    "hub.manage",
                    "restore",
                    stdin=source,
                )
            rollback.compose(*old, *up)
            recovered = Person(rollback.port)
            recovered.call("login", data={"handle": "test-b", "password": pw})
            assert recovered.call(path)["draft"]["answer"] == "旧版草稿"
            assert len(recovered.call("members")["members"]) == 2
            assert recovered.call("tokens") == []
            print(
                "PASS rollback to the original image and snapshot on a fresh volume",
                flush=True,
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--from-image", required=True, help="Locally retained older Hub image tag (0.1 through 0.7)"
    )
    if not __debug__:
        raise SystemExit("Run with Python assertions enabled")
    upgrade(parser.parse_args().from_image)
