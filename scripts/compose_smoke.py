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
import urllib.error
import urllib.parse
import urllib.request
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

ROOT = Path(__file__).resolve().parents[1]


def free_port():
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


class Person:
    def __init__(self, port, token=None, route=None):
        self.route = route or secrets.token_hex(32)
        self.base = f"http://127.0.0.1:{port}/api/v1/"
        self.web = urllib.request.build_opener(
            urllib.request.ProxyHandler({}),
            urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
        )
        if token:
            self.web.addheaders = [
                ("Authorization", "Bearer " + token),
                ("X-Desk-Session", self.route),
            ]

    def hidden(self, path):
        try:
            self.call(path)
        except urllib.error.HTTPError as exc:
            assert exc.code == 404
        else:
            raise AssertionError("unapproved or cross-session letter was visible")

    def call(self, path, *, data=None, method=None):
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(
            self.base + path,
            data=body,
            method=method,
            headers={
                "Content-Type": "application/json",
                "X-Desk": "1",
                "X-Desk-Protocol": "2",
                "X-Desk-Mode": "0",
            },
        )
        with self.web.open(req, timeout=15) as response:
            return json.load(response)


def pair(port, owner):
    client = Person(port)
    setup = client.call("pair/start", method="POST")
    owner.call("pair/approve", data={"code": setup["code"], "with_desk": True, "with_topics": True})
    grant = client.call("pair/claim", data={"claim": setup["claim"]})
    assert grant["screen"] and grant["token"]
    return grant


def read_published_reply(sender, letter, expected):
    path = "letters/" + letter
    assert not {"question", "answer", "source", "topic"} & sender.call(path).keys()
    receipt = sender.call(path + "/read", data={})
    assert receipt["answer"] == expected and receipt["source"] == "测试资料"
    assert "question" not in receipt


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
                    "name": "体验员" + str(i),
                    "avatar": ("look1-270087131", "01" * 2048, "fox")[i % 3],
                },
            )
            return user

        register(0, code, first)
        with (
            first.web.open(first.base + "plugin/marketplace.zip", timeout=8) as response,
            ZipFile(BytesIO(response.read())) as market,
        ):
            assert market.testzip() is None
            assert "plugins/hub/hooks/hooks.json" in market.namelist()
            assert "plugins/hub/bin/wake.mjs" in market.namelist()
            assert "plugins/hub/bin/view.mjs" in market.namelist()
            assert "plugins/hub/lib/reader.mjs" in market.namelist()
            assert "plugins/hub/lib/control.mjs" in market.namelist()
            assert "plugins/hub/skills/control/SKILL.md" in market.namelist()
            assert "plugins/hub/lib/watch.mjs" in market.namelist()
            assert "plugins/hub/skills/watch/SKILL.md" in market.namelist()
            assert "plugins/hub/lib/portrait.mjs" in market.namelist()
            assert "plugins/hub/lib/looks.mjs" in market.namelist()
            for asset_name in ("avatar.mjs", "looks.mjs"):
                address = first.base.removesuffix("api/v1/") + "assets/" + asset_name
                with first.web.open(address, timeout=8) as module:
                    assert "javascript" in module.headers["Content-Type"]
                    body = module.read()
                    if asset_name == "looks.mjs":
                        assert json.loads(body.removeprefix(b"export default ")) == json.loads(
                            market.read("plugins/hub/lib/looks.json")
                        )
                    else:
                        assert body == market.read("plugins/hub/lib/avatar.mjs")
            asset = first.base.removesuffix("api/v1/") + "assets/companions.js"
            with first.web.open(asset, timeout=8) as js:
                assert "javascript" in js.headers["Content-Type"]
                assert js.read() == market.read("plugins/hub/lib/companions.mjs")
            assert "plugins/hub/skills/avatar/SKILL.md" in market.namelist()
            assert (
                json.loads(market.read(".claude-plugin/marketplace.json"))["name"]
                == "agent-team-hub"
            )
        codes = first.call("invites", data={"count": 14})
        with concurrent.futures.ThreadPoolExecutor(6) as pool:
            people = list(
                pool.map(lambda i: register(i + 1, codes[i]["code"], Person(self.port)), range(14))
            )
            residents = first.call("members")["members"]
            assert len(residents) == 15
            assert all(set(r) == {"name", "avatar", "version", "id", "active"} for r in residents)

            def setup_pair(i):
                owner = ([first] + people)[i]
                grant = pair(self.port, owner)
                api, sales = Person(self.port, grant["token"]), Person(self.port, grant["token"])
                api.desk = Person(self.port, grant["screen"])
                for agent, project in [(api, "交易"), (sales, "客户演示")]:
                    agent.card = agent.call(
                        "agents",
                        data={
                            "name": f"{project}助手 {i}",
                            "mission": "核对资料并给出公开依据",
                            "project": project,
                            "skills": [project],
                        },
                    )
                return api, sales

            pairs = list(pool.map(setup_pair, range(15)))
            assert len(first.call("agents")["agents"]) == 30
            sender = pairs[0][0]

            def send(i):
                recipient, other = pairs[i + 1]
                sent = sender.call(
                    "plugin/send",
                    data={
                        "client_id": secrets.token_hex(16),
                        "agent_id": recipient.card["agent_id"],
                        "agent_version": recipient.card["version"],
                        **(
                            {
                                "from_agent_id": sender.card["agent_id"],
                                "from_agent_version": sender.card["version"],
                            }
                            if i % 2
                            else {}
                        ),
                        "topic": f"资料核对 {i}",
                        "question": "哪一版资料可供演示？",
                    },
                )
                assert sent["by_plugin"] and sent["state"] == "open"
                recipient.hidden("letters/" + sent["id"])
                other.hidden("letters/" + sent["id"])
                return sent["id"]

            ids = [send(i) for i in range(14)]
            before = sender.call("plugin/watch", data={})
            assert before["active"] and not before["notices"]
            assert first.call("letters/pending-count")["total"] == 0

            def accept(i):
                peer = people[i]
                recipient, other = pairs[i + 1]
                summary = peer.call("letters")["items"][0]
                assert summary["id"] == ids[i] and "topic" not in summary
                assert peer.call("letters/pending-count")["total"] == 1
                assert recipient.call("plugin/watch", data={})["notices"] == {"received": 1}
                assert not other.call("plugin/watch", data={})["notices"]
                path = "letters/" + ids[i]
                assert not {"topic", "question", "answer"} & peer.call(path).keys()
                envelope = recipient.call("plugin/inbox")["items"][0]
                assert envelope["id"] == ids[i] and "topic" not in envelope
                assert other.call("plugin/inbox")["items"] == []
                api = "plugin/" + ids[i]
                role = recipient.card["version"]
                manual = i % 2 == 0
                if manual:
                    recipient.call(
                        api + "/decide",
                        data={"action": "accept", "version": 2, "role_version": role},
                    )
                stage = "accepted" if manual else "open"
                reservation = recipient.call(
                    api + "/reserve",
                    data={
                        "operation": secrets.token_hex(16),
                        "intent": "read" if manual else "start",
                        "version": 3 if manual else 2,
                        "role_version": role,
                        "stage": stage,
                    },
                )
                assert peer.call(path)["state"] == stage
                accepted = recipient.call(
                    api + "/confirm",
                    data={k: reservation[k] for k in ("operation", "reservation")},
                )
                assert accepted["state"] == "accepted" and accepted["version"] == 3
                pickup = {k: accepted[k] for k in ("operation", "pickup")}
                other.hidden(path)
                assert other.call("letters?view=assigned")["total"] == 0
                assert recipient.call("letters?view=assigned")["items"][0]["id"] == ids[i]
                assert not peer.call(path)["picked_at"]
                assert "question" not in recipient.call(path)
                assert recipient.call(path + "/read", data=pickup)["picked_at"]
                revision = {"version": 3, "role_version": role}
                revision["draft"] = recipient.call(api + "/draft", data=revision)["draft"]
                recipient.call(
                    api + "/reply",
                    data={
                        **revision,
                        "version": 3,
                        "draft_version": 0,
                        "answer": f"演示版 {i}",
                        "source": "测试资料",
                    },
                )
                assert "answer" not in peer.call(path)

            list(pool.map(accept, range(14)))
            after = sender.call("plugin/watch", data={"cursor": before["cursor"]})
            assert after["notices"] == {"answered": 14}
            assert not sender.call("plugin/watch", data={"cursor": after["cursor"]})["notices"]
            assert not pairs[0][1].call("plugin/inbox?view=progress")["items"]
            assert first.call("letters/pending-count")["total"] == 14
            query = urllib.parse.urlencode({"q": "资料核对", "view": "all"})
            assert first.call("letters?" + query)["total"] == 0
            assert sender.call("letters?view=assigned")["total"] == 14
            assert pairs[0][1].call("letters")["total"] == 0
        print(
            "PASS 15 plugin pairings, 30 agents, private progress, receipts and batched notices",
            flush=True,
        )
        assert sender.desk.call("desk") == first.call("desk")
        owner_image = first.call("desk")["team"]["owner"]["avatar"]
        assert first.call("me")["avatar"].startswith("look1-")
        assert len(owner_image) == 256 and set(owner_image) <= set("0123456789abcdef")
        assert first.call("desk")["team"]["pending"] == 14
        assert len(first.call("desk")["team"]["slots"]) == 3
        for api, _ in pairs:
            api.desk.web.addheaders.append(("X-Desk-Feed", "2"))
        assert "feed" not in first.call("desk")["team"]
        sent = sender.desk.call("desk")["team"]["feed"]
        assert len(sent["out"]) == 6 and not sent["in"]
        assert sent["notice"] == sent["out"][0]["key"]
        for row in sent["out"]:
            assert row["stage"] == "replied"
            assert set(row) == {"peer", "agent", "avatar", "topic", "stage", "key"}
        for i, (peer, _) in enumerate(pairs[1:]):
            received = peer.desk.call("desk")["team"]["feed"]
            assert not received["out"] and len(received["in"]) == 1
            record = received["in"][0]
            assert record["peer"] == "体验员0" and record["agent"] == peer.card["name"]
            assert record["topic"] == f"资料核对 {i}" and record["stage"] == "replied"
        for api, _ in pairs:
            api.desk.web.addheaders.append(("X-Desk-Details", "1"))
        sent = sender.desk.call("desk")["team"]["feed"]
        for row in sent["out"]:
            assert row["mission"] == "核对资料并给出公开依据"
        for peer, _ in pairs[1:]:
            row = peer.desk.call("desk")["team"]["feed"]["in"][0]
            assert row["mission"] == "核对资料并给出公开依据"
            assert set(row) == {"peer", "agent", "avatar", "topic", "stage", "key", "mission"}
        for api, _ in pairs:
            api.desk.web.addheaders.append(("X-Desk-Portraits", "1"))
        sent = sender.desk.call("desk")["team"]["feed"]
        assert all(row["peer_avatar"] and "peer_agent" not in row for row in sent["out"])
        for i, (peer, _) in enumerate(pairs[1:]):
            row = peer.desk.call("desk")["team"]["feed"]["in"][0]
            assert row["avatar"] == peer.card["avatar"]
            if i % 2:
                assert row["peer_agent"] == sender.card["name"]
                assert row["peer_avatar"] == sender.card["avatar"]
            else:
                assert "peer_agent" not in row and row["peer_avatar"] == owner_image
        print(
            "PASS 15 members, 14 exchanges, 3 legacy slots, private titles, missions and both portrait modes",
            flush=True,
        )
        snapshot = self.manage("backup")
        self.compose("restart", "hub")
        self.up()
        assert len(first.call("letters")["items"]) == 14
        assert len(first.call("agents")["agents"]) == 30
        assert sender.call("letters?view=assigned")["total"] == 14
        assert sender.desk.call("desk")["team"]["feed"] == sent
        for i, letter in enumerate(ids):
            assert "answer" not in first.call("letters/" + letter)
            read_published_reply(sender, letter, f"演示版 {i}")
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
                agents = user.call("agents")["agents"]
                assert len(agents) == 30 and all("online" not in a for a in agents)
                assert len(user.call("letters")["items"]) == 14
                assert user.call("tokens") == []
                renewed = Person(restored.port, pair(restored.port, user)["token"], sender.route)
                read_published_reply(renewed, ids[0], "演示版 0")
                assert user.call("letters/" + ids[0])["picked_at"]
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
