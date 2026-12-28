"""Opt-in: production plugin -> Hub -> sibling Bridge -> /desk:device, on loopback."""

import os
import threading
from pathlib import Path
from unittest.mock import Mock

import pytest
from test_agents import CARD, session, task
from test_native_plugin import NODE, Desk
from test_plugin import pair

REPO = os.getenv("TEAM_HUB_DESK_REPO")


@pytest.mark.skipif(not REPO or not NODE, reason="set TEAM_HUB_DESK_REPO and install Node.js")
def test_personal_api(tmp_path, monkeypatch, lab, people):
    monkeypatch.syspath_prepend(str(Path(REPO).resolve(strict=True) / "bridge"))
    from desk_bridge import DeskServer, DeskStore
    from desk_personal import PersonalDesk

    _, sender, receiver = people
    product = Desk(tmp_path, "product")
    config = product.pair(lab, receiver, True)
    avatar = "12af" * 64
    role = product.confirm(product.run("create", **{**CARD, "avatar": avatar}))["role"]
    source = session(lab, pair(lab, sender)["token"], "1" * 64)
    work = task(role)
    sent = source.post("plugin/send", json=work).raise_for_status().json()
    clock = [0]
    store = DeskStore()
    store.personal = PersonalDesk(product.home / "desk-link.json", clock=lambda: clock[0])
    with DeskServer(("127.0.0.1", 0), store) as server:
        monkeypatch.setenv("AGENT_DESK_PORT", str(server.server_port))
        thread = threading.Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            store.personal.poll()
            actual = product.command("device")
            assert actual["bridge"] and actual["team"] == "ready" and actual["pending"] == 1
            assert not actual["screen_live"] and not actual["team_display"]
            frame = store.snapshot()["team"]
            assert frame["slots"] == [
                {
                    "kind": "accept",
                    "peer": sender.me["name"],
                    "agent": CARD["name"],
                    "avatar": avatar,
                }
            ]
            for secret in (
                work["topic"],
                work["question"],
                product.sid,
                sent["id"],
                config["token"],
            ):
                assert secret not in str(frame) + str(actual)
            product.confirm(product.run("accept", letter_id=sent["id"], version=sent["version"]))
            grant = next(t for t in receiver.get("tokens").json() if t["scope"] == "screen")
            receiver.put(
                "tokens/" + grant["id"] + "/topics", json={"enabled": True}
            ).raise_for_status()
            clock[0] += 11
            store.personal.poll()
            assert store.snapshot()["team"]["slots"][0]["kind"] == "reply"
            snapshot = store.write_live_snapshot(tmp_path / "live.json")
            item = snapshot["team"]["feed"]["in"][0]
            assert (item["topic"], item["stage"]) == (work["topic"], "accepted")
            assert item["peer"] == sender.me["name"] and item["agent"] == role["name"]
            assert item["mission"] == role["mission"]
            assert work["question"] not in str(snapshot)
            assert "feed" not in (tmp_path / "live.json").read_text(encoding="utf8")
            actual = product.command("device")
            assert actual["question_titles"] and not actual["question_display"]
            assert not actual["agent_descriptions"]
            server.device = Mock()
            server.device.status.return_value = {"status": "LIVE=1 TEAM=1 TEAM_FEED=2"}
            legacy = product.command("device")
            assert legacy["question_display"] and not legacy["agent_descriptions"]
            server.device.status.return_value = {"status": "LIVE=1 TEAM=1 TEAM_FEED=2 TEAM_DESC=1"}
            actual = product.command("device")
            assert actual["question_display"] and actual["agent_descriptions"]
            server.device = None
            assert work["topic"] not in str(actual)
            assert role["mission"] not in str(actual)
            product.run("read", letter_id=sent["id"])
            clock[0] += 11
            store.personal.poll()
            assert store.snapshot()["team"]["feed"]["in"][0]["stage"] == "working"
            receiver.delete("tokens/" + config["connection"]).raise_for_status()
            clock[0] += 11
            store.personal.poll()
            assert "team" not in store.snapshot()
            assert product.command("device")["team"] == "revoked"
            assert product.command("disconnect")["local_connection_removed"]
            store.personal.poll()
            assert product.command("device")["team"] == "unpaired"
        finally:
            server.shutdown()
            thread.join(timeout=3)
            assert not thread.is_alive()
