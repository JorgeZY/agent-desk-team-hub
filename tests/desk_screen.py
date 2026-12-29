"""Isolated USB substitute driving the real DeskDevice and Bridge HTTP code."""

import json
import os
import secrets
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock, patch

from hub.db import digest

REPORT = b"DESK/1 PSRAM=1 LIVE=1 TEAM=1 TEAM_FEED=2 TEAM_DESC=1 TEAM_PEER=1 TEAM_OPS=1\n"


@contextmanager
def screen_bridge(repo, desk, profiles):
    with patch.object(sys, "path", [str(Path(repo) / "bridge"), *sys.path]):
        from desk_bridge import DeskDevice, DeskServer, DeskStore
        from desk_personal import PersonalDesk

    store = DeskStore()
    store.personal = PersonalDesk(desk.home / "desk-link.json")
    serial = Mock()
    serial.Serial.return_value.is_open = True
    with patch.dict(sys.modules, {"serial": serial}):
        device = DeskDevice("simulated")
    device.link.write.side_effect = len
    with DeskServer(("127.0.0.1", 0), store, device) as server:
        key = server.interaction_key = secrets.token_bytes(32)
        for profile in profiles:
            profile["AGENT_DESK_PORT"] = str(server.server_port)
            root = Path(profile["CLAUDE_CONFIG_DIR"])
            root.mkdir(parents=True, exist_ok=True)
            path = root / f".agent-desk-interaction-{server.server_port}.key"
            with path.open("xb") as writer:
                os.chmod(path, 0o600)
                writer.write(key)
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            screen = Screen(device, store, server.server_port)
            screen.server = server
            yield screen
        finally:
            server.shutdown()
            thread.join(timeout=3)
            assert not thread.is_alive()


class Screen:
    def __init__(self, device, store, port):
        self.device = device
        self.store = store
        self.port = port
        self.frame = {}

    def tick(self, action="", refresh=False, report=REPORT):
        if refresh:
            self.store.personal.refresh()
        self.store.personal.poll()
        self.device.link.read_all.return_value = report + action.encode("ascii")
        self.device.link.write.reset_mock()
        self.device.publish(self.store.snapshot())
        raw = b"".join(c.args[0] for c in self.device.link.write.call_args_list).splitlines()[0]
        self.frame = json.loads(raw)
        return self.frame.get("team", {}).get("feed", {})

    def row(self, letter):
        feed = self.frame["team"]["feed"]
        return next(i for i in feed["in"] if i["key"] == digest(feed["stream"] + letter["id"])[:16])

    def wait(self, fn, timeout=10):
        until = time.monotonic() + timeout
        while time.monotonic() < until:
            self.tick()
            value = fn()
            if value:
                return value
            time.sleep(0.11)
        raise AssertionError(
            "no matching state, got "
            + str(
                [
                    (r["stage"], r.get("op", {}).get("action"))
                    for r in self.frame.get("team", {}).get("feed", {}).get("in", [])
                ]
            )
        )

    def button(self, letter, op, **kw):
        def check():
            control = self.row(letter).get("op", {})
            return control.get("ticket") if control.get("action") == op else None

        return self.wait(check, **kw)

    def tap(self, ticket, action, repeat=1):
        return self.tick(f"team {ticket} {action}\n" * repeat)

    def review(self, letter):
        token = self.button(letter, "review", timeout=16)
        self.tap(token, "review")
        view = self.wait(lambda: self.frame["team"]["feed"].get("review"))
        assert view["ticket"] == token and view["send"] != token
        return view


class Touch:
    """Feed real wire frames through the firmware parser and press LVGL buttons."""

    def __init__(self, process):
        self.process = process

    def write(self, msg):
        self.process.stdin.write(msg + b"\n")
        self.process.stdin.flush()
        output = self.process.stdout.readline().strip()
        assert output
        return output.decode("ascii")

    def show(self, dev):
        assert self.write(json.dumps(dev.frame, ensure_ascii=False).encode("utf8")) == "ok"

    def tap(self, x, y, expected="ok"):
        assert self.write(f"tap {x} {y}".encode("ascii")) == expected

    def select(self, dev, letter):
        self.show(dev)
        assert self.write(b"hub") == "ok"
        rows = dev.frame["team"]["feed"]["in"]
        idx = rows.index(dev.row(letter))
        assert idx < 3
        self.tap(180, 81 + 73 * idx)

    def press(self, dev, ticket, action, x=360, y=237):
        line = self.write(f"tap {x} {y}".encode("ascii"))
        assert line == f"team {ticket} {action}"
        # Duplicate the physical line to simulate a serial replay.
        dev.tick((line + "\n") * 2)


@contextmanager
def lvgl(binary):
    proc = subprocess.Popen([str(binary), "--wire"], stdin=subprocess.PIPE, stdout=subprocess.PIPE)
    try:
        yield Touch(proc)
    finally:
        if proc.poll() is None:
            proc.communicate(input=b"quit\n", timeout=8)
        assert proc.wait(timeout=1) == 0
