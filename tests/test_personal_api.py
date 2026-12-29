"""Opt-in: production plugin -> Hub -> sibling Bridge -> /desk:device, on loopback."""

import json
import os
import subprocess
import sys
import threading
from http.client import HTTPConnection
from pathlib import Path
from unittest.mock import Mock

import pytest
from test_agents import CARD, register, session, task
from test_native_plugin import NODE, Desk
from test_plugin import pair
from test_town import display

from hub.avatar import DESK_RGB, pocket

REPO = os.getenv("TEAM_HUB_DESK_REPO")


@pytest.mark.skipif(not REPO or not NODE, reason="set TEAM_HUB_DESK_REPO and install Node.js")
def test_personal_api(tmp_path, monkeypatch, lab, people):
    monkeypatch.syspath_prepend(str(Path(REPO).resolve(strict=True) / "bridge"))
    from desk_bridge import DeskServer, DeskStore
    from desk_personal import PersonalDesk

    _, sender, receiver = people
    custom = "cf01" * 64
    sender.put(
        "me", json={"name": sender.me["name"], "avatar": custom, "version": 1}
    ).raise_for_status()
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
                    "peer_avatar": custom,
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
            assert item["peer_avatar"] == custom and item["avatar"] == avatar
            assert work["question"] not in str(snapshot)
            assert "feed" not in (tmp_path / "live.json").read_text(encoding="utf8")
            assert custom not in (tmp_path / "live.json").read_text(encoding="utf8")
            local = HTTPConnection("127.0.0.1", server.server_port, timeout=3)
            try:
                local.request("GET", "/status")
                status = local.getresponse()
                assert status.status == 200
                raw = status.read()
                assert custom.encode() not in raw and b"peer_avatar" not in raw
            finally:
                local.close()
            actual = product.command("device")
            assert actual["question_titles"] and not actual["question_display"]
            assert not actual["agent_descriptions"]
            server.device = Mock()
            server.device.status.return_value = {"status": "LIVE=1 TEAM=1 TEAM_FEED=2"}
            legacy = product.command("device")
            assert legacy["question_display"] and not legacy["agent_descriptions"]
            assert not legacy["visitor_portraits"]
            server.device.status.return_value = {
                "status": "LIVE=1 TEAM=1 TEAM_FEED=2 TEAM_DESC=1 TEAM_PEER=1"
            }
            actual = product.command("device")
            assert actual["question_display"] and actual["agent_descriptions"]
            assert actual["visitor_portraits"] and custom not in str(actual)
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


@pytest.mark.skipif(not REPO or not NODE, reason="set TEAM_HUB_DESK_REPO and install Node.js")
@pytest.mark.parametrize("detailed", [False, True], ids=["original", "detailed"])
def test_visitor_usb_frame(tmp_path, monkeypatch, lab, people, robot_pixels, detailed):
    """Render a real Bridge frame, using a serial stand-in and only synthetic accounts."""
    monkeypatch.syspath_prepend(str(Path(REPO).resolve(strict=True) / "bridge"))
    from desk_bridge import DeskDevice, DeskStore
    from desk_personal import BASES, PersonalDesk

    _, sender, receiver = people
    sender.put("me", json={"name": "小林", "avatar": "panda", "version": 1}).raise_for_status()
    source = Desk(tmp_path, "visitor")
    source.pair(lab, sender)
    custom = {
        "hair": "waves",
        "color": "violet",
        "hat": "stars",
        "item": "star",
        "glasses": "round",
    }
    personal_art = {"design": custom} if detailed else {"pixels": robot_pixels}
    source.confirm(source.run("avatar", **personal_art))
    sender_art = sender.get("me").json()["avatar"]
    author = {**CARD, "name": "研究员松果"}
    if detailed:
        author["avatar"] = {"design": {"hair": "cat", "item": "camera", "scarf": "blue"}}
    costume = source.confirm(source.run("create", **author))["role"]
    device, recipient, _ = display(lab, receiver)
    hd = "".join("".join(c * 4 for c in row) * 4 for row in robot_pixels)
    target = register(
        recipient, name="产品小獭", avatar=hd if detailed else "fox", mission="核对演示范围"
    )
    for personal in (False, True):
        visitor = (
            {}
            if personal
            else {"from_agent_id": costume["agent_id"], "from_agent_version": costume["version"]}
        )
        preview = source.run(
            "delegate",
            agent_id=target["agent_id"],
            agent_version=target["version"],
            topic="周五能演示批量导出吗？" if personal else "支持哪些导出格式？",
            question="synthetic private details",
            **visitor,
        )
        assert source.confirm(preview)["committed"] == "delegate"

    link = tmp_path / "desk-link.json"
    token = device.headers["Authorization"].split()[1]
    link.write_text(json.dumps({"url": lab.url, "token": token}), encoding="utf8")
    store = DeskStore()
    store.personal = PersonalDesk(link)
    store.personal.poll()
    serial = Mock()
    serial.Serial.return_value.is_open = True
    monkeypatch.setitem(sys.modules, "serial", serial)
    desk = DeskDevice("simulated")
    desk.link.read_all.return_value = (
        b"DESK/1 PSRAM=1 LIVE=1 TEAM=1 TEAM_FEED=2 TEAM_DESC=1 TEAM_PEER=1\nTOUCH/1 REPORTS=12\n"
    )
    desk.link.write.side_effect = len
    desk.publish(store.snapshot())
    wire = b"".join(call.args[0] for call in desk.link.write.call_args_list).splitlines()[0]
    assert b"synthetic private details" not in wire and token.encode() not in wire
    rows = json.loads(wire)["team"]["feed"]["in"]
    expected = (
        [pocket(sender_art), pocket(costume["avatar"])]
        if detailed
        else ["".join(robot_pixels), BASES["mint"]]
    )
    assert [row["peer_avatar"] for row in rows] == expected
    assert [row.get("peer_agent") for row in rows] == [None, costume["name"]]
    assert all(
        row["avatar"] == ("".join(robot_pixels) if detailed else BASES["fox"])
        and row["peer"] == "小林"
        for row in rows
    )
    if detailed:
        assert sender_art.startswith("look1-") and costume["avatar"].startswith("look1-")
        assert b"look1-" not in wire and hd.encode() not in wire
    if simulator := os.getenv("TEAM_HUB_DESK_SIM"):
        frame = tmp_path / "frame.json"
        frame.write_bytes(wire)
        ppm = tmp_path / "visitors.ppm"
        subprocess.run(
            [
                str(Path(simulator).resolve(strict=True)),
                "--headless",
                "--live-file",
                str(frame),
                "--hub",
                "--snapshot",
                str(ppm),
            ],
            check=True,
            cwd=tmp_path,
            timeout=20,
            env={**os.environ, "SDL_VIDEODRIVER": "dummy", "SDL_AUDIODRIVER": "dummy"},
        )
        pixels = ppm.read_bytes()
        header = b"P6\n480 272\n255\n"
        assert pixels.startswith(header) and len(pixels) == len(header) + 480 * 272 * 3
        rgb = pixels[len(header) :]
        # Compare every opaque pixel against the Hub palette. The active
        # visitor can hop two pixels while the target stands still.
        assert len(DESK_RGB) == 15
        palette = [None, *DESK_RGB]

        def matches(grid, left, top):
            for i, key in enumerate(grid):
                if key == "0":
                    continue
                start = ((top + 2 * (i // 16)) * 480 + left + 2 * (i % 16)) * 3
                for offset in (start, start + 480 * 3):
                    if rgb[offset : offset + 6] != palette[int(key, 16)] * 2:
                        return False
            return True

        for index, row in enumerate(rows):
            y = 66 + index * 73
            assert any(matches(row["peer_avatar"], 22, y - hop) for hop in (0, 2))
            assert matches(row["avatar"], 78, y)
        if capture := os.getenv("TEAM_HUB_HD_SHOT" if detailed else "TEAM_HUB_DESK_SHOT"):
            Path(capture).write_bytes(pixels)
