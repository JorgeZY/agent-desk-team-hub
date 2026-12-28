"""End-to-end verification in NEW isolated Compose projects, using only the Python stdlib.

Run from a checkout on a Docker host. No connection to the operator's Team Hub.
"""

import argparse
import concurrent.futures
import contextlib
import http.cookiejar
import json
import os
import secrets
import socket
import subprocess
import tempfile
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Person:
    def __init__(self, port):
        self.base = f"http://127.0.0.1:{port}/api/v1/"
        self.web = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )

    def call(self, path, *, data=None, method=None):
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(
            self.base + path,
            data=body,
            method=method,
            headers={
                "Content-Type": "application/json",
                "X-Desk": "1",
            },
        )
        with self.web.open(req, timeout=15) as response:
            return json.load(response)


class Instance:
    def __init__(self):
        self.name = "desk-test-" + secrets.token_hex(8)
        self.port = free_port()
        self.env = {
            **os.environ,
            "HUB_BIND": "127.0.0.1",
            "HUB_PORT": str(self.port),
            "HUB_ORIGIN": "",
        }

    def compose(self, *args, capture=False, stdin=None):
        result = subprocess.run(
            ["docker", "compose", "-p", self.name, "-f", "compose.yaml", *args],
            cwd=ROOT,
            env=self.env,
            check=True,
            stdin=stdin,
            text=True,
            stdout=subprocess.PIPE if capture else None,
        )
        return result.stdout.strip() if capture else None

    def up(self):
        self.compose("up", "--no-build", "-d", "--wait", "--wait-timeout", "90")

    def manage(self, command):
        return self.compose(
            "exec", "-T", "hub", "python", "-m", "hub.manage", command, capture=True
        )

    def check(self):
        code = self.manage("bootstrap")
        first = Person(self.port)
        assert first.call("setup") == {"first": True, "me": None}
        pw = secrets.token_urlsafe(20)

        def register(i, invite, user):
            user.me = user.call(
                "join",
                data={
                    "code": invite,
                    "handle": "demo" + str(i),
                    "password": pw,
                    "role": "产品",
                    "name": "体验员" + str(i),
                    "avatar": "fox",
                    "agent": "赤豆",
                    "skills": ["资料核对"],
                },
            )
            return user

        register(0, code, first)
        codes = first.call("invites", data={"count": 14})
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            people = list(
                pool.map(lambda i: register(i + 1, codes[i]["code"], Person(self.port)), range(14))
            )
            assert len(first.call("members")["members"]) == 15

            def send(i):
                draft = first.call(
                    "letters",
                    data={
                        "client_id": secrets.token_hex(16),
                        "recipient": people[i].me["id"],
                        "topic": f"资料核对 {i}",
                        "question": "哪一版资料可供演示？",
                    },
                )
                first.call(
                    f"letters/{draft['id']}/actions", data={"action": "publish", "version": 1}
                )
                return draft["id"]

            ids = [send(i) for i in range(14)]

            def accept(i):
                peer = people[i]
                assert peer.call("letters")["items"][0]["id"] == ids[i]
                path = "letters/" + ids[i]
                peer.call(path + "/actions", data={"action": "accept", "version": 2})
                peer.call(
                    path + "/reply",
                    method="PUT",
                    data={
                        "version": 3,
                        "draft_version": 0,
                        "answer": f"演示版 {i}",
                        "source": "测试资料",
                    },
                )
                peer.call(
                    path + "/actions", data={"action": "release", "version": 3, "draft_version": 1}
                )

            list(pool.map(accept, range(14)))
        assert first.call("desk")["team"]["pending"] == 14
        assert len(first.call("desk")["team"]["slots"]) == 3
        print("PASS 15 members, 14 private exchanges, 3 Desk slots", flush=True)
        snapshot = self.manage("backup")
        self.compose("restart", "hub")
        self.up()
        assert len(first.call("letters")["items"]) == 14
        for i, letter in enumerate(ids):
            assert first.call("letters/" + letter)["answer"] == f"演示版 {i}"
        print("PASS restart preserved sessions and all replies", flush=True)
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "snapshot.sqlite3"
            self.compose("cp", "hub:" + snapshot, str(path))
            assert path.read_bytes().startswith(b"SQLite format 3")
            with isolated() as restored:
                # A named volume is initialized from the image by Compose. Never touch an existing volume.
                with path.open("rb") as stream:
                    restored.compose(
                        "run",
                        "--rm",
                        "--no-deps",
                        "-T",
                        "hub",
                        "python",
                        "-m",
                        "hub.manage",
                        "restore",
                        stdin=stream,
                    )
                restored.up()
                user = Person(restored.port)
                user.call("login", data={"handle": "demo0", "password": pw})
                assert len(user.call("members")["members"]) == 15
                assert len(user.call("letters")["items"]) == 14
                assert user.call("letters/" + ids[0])["answer"] == "演示版 0"
        print("PASS live SQLite backup restored into a new project", flush=True)


@contextlib.contextmanager
def isolated():
    project = Instance()
    try:
        yield project
    finally:
        project.compose("down", "-v", "--remove-orphans")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--no-build", action="store_true", help="Use the locally built image")
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Run Python with assertions enabled")
    with isolated() as project:
        if not args.no_build:
            project.compose("build", "hub")
        project.up()
        project.check()


if __name__ == "__main__":
    main()
