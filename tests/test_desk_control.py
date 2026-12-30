"""Bridge-assisted decisions must still satisfy the Hub's role, pair and revision checks."""

import json
import os
import shutil
import subprocess
import uuid
from contextlib import contextmanager
from http.client import HTTPConnection

import pytest
from desk_screen import lvgl, screen_bridge
from fastapi import HTTPException
from handoff_client import confirm, enroll, pickup, reserve
from test_agents import CARD, register, session, task
from test_native_plugin import HOOK, NODE, Desk
from test_plugin import pair

from hub import letters

REPO = os.getenv("TEAM_HUB_DESK_REPO")


def topics(user, enabled=True):
    key = next(t["id"] for t in user.get("tokens").json() if t["scope"] == "screen")
    user.put(f"tokens/{key}/topics", json={"enabled": enabled}).raise_for_status()


def test_scoped_screen_recheck(lab, people):
    _, sender, person = people
    config = pair(lab, person, True)
    target = session(lab, config["token"], "2" * 64)
    other = session(lab, config["token"], "3" * 64)
    alt = session(lab, pair(lab, person)["token"], "2" * 64)
    source = session(lab, pair(lab, sender)["token"], "4" * 64)
    screen = lab.client(config["screen"])
    agent = register(target)
    work = task(agent)
    sent = source.post("plugin/send", json=work).raise_for_status().json()
    decision = {"action": "accept", "version": sent["version"]}
    path = "plugin/" + sent["id"]
    assert screen.post("plugin/desk", json={"stream": "0" * 16}).status_code == 401
    assert target.post("plugin/desk", json={"stream": "0" * 16}).status_code == 403
    topics(person)
    view = screen.get("desk", headers={"X-Desk-Feed": "2"}).json()["team"]["feed"]
    legacy = {"stream": view["stream"]}
    assert target.post("plugin/desk", json=legacy).json() == {"items": [], "manual_only": True}
    assert target.post(path + "/decide", json={**decision, **legacy}).status_code == 403
    d = {**legacy, **enroll(target, device=True)}
    assert other.post("plugin/desk", json=d).status_code == 409
    assert alt.post("plugin/desk", json=d).status_code == 403
    items = target.post("plugin/desk", json=d).raise_for_status().json()["items"]
    assert len(items) == 1 and items[0]["key"] == view["in"][0]["key"]
    assert items[0]["agent"] == agent["agent_id"] and items[0]["id"] == sent["id"]
    assert not set(items[0]) & {"question", "topic", "peer", "mission", "sender", "session"}
    assert (
        target.post(path + "/decide", json={**decision, **legacy, "action": "decline"}).status_code
        == 403
    )
    booking = reserve(target, sent["id"], **d).raise_for_status().json()
    topics(person, False)
    assert confirm(target, booking).status_code == 409
    topics(person)
    assert confirm(target, booking).status_code == 409
    assert reserve(target, sent["id"], **d).status_code == 409
    d = {**legacy, **enroll(target, uuid.uuid4().hex, device=True)}
    booking = reserve(target, sent["id"], **d).raise_for_status().json()
    accepted = confirm(target, booking).raise_for_status().json()
    assert accepted["state"] == "accepted"
    approved = pickup(target, accepted).raise_for_status().json()
    role = {"version": approved["version"], "role_version": items[0]["role_version"]}
    draft = target.post(path + "/draft", json=role).raise_for_status().json()
    reply = {
        **d,
        **role,
        **draft,
        "answer": "Only if reviewed",
        "source": "ref",
        "draft_version": 0,
    }
    topics(person, False)
    assert target.post(path + "/reply", json=reply).status_code == 403
    topics(person)
    assert target.post(path + "/reply", json=reply).status_code == 409
    assert other.post(path + "/reply", json=reply).status_code == 404
    assert alt.post(path + "/reply", json=reply).status_code == 403
    d = {**legacy, **enroll(target, uuid.uuid4().hex, device=True)}
    reply.update(d)
    assert (
        target.post(path + "/reply", json={**reply, "version": sent["version"]}).status_code == 409
    )
    target.put(
        "agents/" + agent["agent_id"], json={**CARD, "version": agent["version"], "paused": True}
    ).raise_for_status()
    assert target.post("plugin/desk", json=d).json() == {"items": []}
    assert target.post(path + "/reply", json=reply).status_code == 409
    assert source.post("letters/" + sent["id"] + "/read").json()["answer"] is None


def test_recent_six_are_selected_before_filtering(lab, people):
    _, a, b = people
    config = pair(lab, b, True)
    topics(b)
    target = session(lab, config["token"], "1" * 64)
    other = session(lab, config["token"], "2" * 64)
    source = session(lab, pair(lab, a)["token"], "3" * 64)
    one = register(target)
    two = register(other, name="另一个角色")
    sent = source.post("plugin/send", json=task(one)).raise_for_status().json()
    for _ in range(6):
        source.post("plugin/send", json=task(two)).raise_for_status()
    feed = (
        lab.client(config["screen"])
        .get("desk", headers={"X-Desk-Feed": "2"})
        .json()["team"]["feed"]
    )
    d = {"stream": feed["stream"], **enroll(target, device=True)}
    alt = {"stream": feed["stream"], **enroll(other, device=True)}
    assert len(other.post("plugin/desk", json=alt).json()["items"]) == 6
    assert target.post("plugin/desk", json=d).json()["items"] == []
    assert reserve(target, sent["id"], **d).status_code == 409


@contextmanager
def listener(desk, profile, event=None, **kwargs):
    # An idle host starts a listener on startup. Only an actual submitted
    # prompt can send the corresponding Stop and hand off to a new listener.
    if event is None:
        event = "Stop" if desk.submitted or "prompt_id" in kwargs else "SessionStart"
    if event == "Stop" and desk.submitted:
        kwargs.setdefault("prompt_id", desk.submitted)
    args = {"cwd": str(desk.root), "hook_event_name": event, "session_id": desk.sid, **kwargs}
    p = subprocess.Popen(
        [NODE, str(HOOK.with_name("wake.mjs"))],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        cwd=desk.root,
        env={
            **os.environ,
            "CLAUDE_CODE_ENTRYPOINT": "cli",
            **profile,
            "TEAM_HUB_HOME": str(desk.home),
            "CLAUDE_PROJECT_DIR": str(desk.root),
        },
    )
    try:
        p.stdin.write(json.dumps(args).encode())
        p.stdin.close()
        yield p
    finally:
        if p.poll() is None:
            p.terminate()
        p.wait(timeout=5)
        p.stdout.close()
        p.stderr.close()


def setup(tmp_path, lab, people):
    _, a, b = people
    desk = Desk(tmp_path, "desk")
    desk.pair(lab, b, True)
    topics(b)
    role = desk.confirm(desk.run("create", **CARD, instructions="Never send local notes"))["role"]
    source = session(lab, pair(lab, a)["token"], "4" * 64)
    work = task(role)
    sent = source.post("plugin/send", json=work).raise_for_status().json()
    profile = {"CLAUDE_CONFIG_DIR": str(tmp_path / "claude")}
    return desk, source, work, sent, profile


requires_bridge = pytest.mark.skipif(
    not REPO or not NODE, reason="set TEAM_HUB_DESK_REPO and install Node.js"
)


@requires_bridge
def test_explicit_original_session_only(tmp_path, lab, people, monkeypatch):
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    desk, source, work, sent, profile = setup(tmp_path, lab, people)
    assert not desk.command("control")["enabled"]
    assert "error" in desk.run("control", value="on")
    assert desk.command("control", "on", agent_id="test") is None
    assert desk.command("control", "on", command_source="projectSettings") is None
    assert not desk.command("control", "status")["enabled"]
    with listener(desk, profile) as muted:
        assert muted.wait(timeout=5) == 0 and not muted.stderr.read()
    assert desk.command("watch", "on")["enabled"]
    with listener(desk, profile) as p:
        assert p.wait(timeout=5) == 2
        notice = p.stderr.read().decode()
        assert notice.startswith("HUB_NOTICE ") and "新问题待确认" in notice
        assert not any(
            v in notice for v in ("HUB_WAKE", sent["id"], work["topic"], work["question"])
        )
        assert source.get(f"plugin/{sent['id']}/envelope").json()["state"] == "open"
    notice_turn = desk.notify(notice)
    assert "error" in desk.model(notice_turn, "inbox")
    assert desk.command("control", "on")["enabled"]
    assert not desk.command("control", session_id=str(uuid.uuid4()))["enabled"]
    for mode in ("sdk-cli", "sdk-py", ""):
        with listener(desk, {**profile, "CLAUDE_CODE_ENTRYPOINT": mode}) as p:
            assert p.wait(timeout=3) == 0 and not p.stderr.read()
    with listener(desk, profile, agent_type="worker") as p:
        assert p.wait(timeout=3) == 0
    with screen_bridge(REPO, desk, [profile]) as dev:
        with listener(desk, profile) as p:
            handle = dev.button(sent, "start")
            assert source.get(f"plugin/{sent['id']}/envelope").json()["state"] == "open"
            assert work["question"] not in str(dev.frame) and sent["id"] not in str(dev.frame)
            dev.tap(handle, "start", repeat=3)
            dev.wait(lambda: p.poll() is not None)
            assert p.returncode == 2 and p.stdout.read() == b""
            notice = p.stderr.read().decode()
            assert notice.startswith("HUB_WAKE " + sent["id"])
            assert all(
                k not in notice for k in (work["topic"], work["question"], desk.sid, str(desk.root))
            )
        turn = desk.notify(notice)
        item = desk.model(turn, "read", letter_id=sent["id"])["letter"]
        answer = dict(
            letter_id=sent["id"],
            version=item["version"],
            answer="Private response\nsecond line",
            source="refs",
        )
        preview = desk.model(turn, "reply", **answer)
        assert preview["local_preview"]
        dev.tick(refresh=True)
        with listener(desk, profile) as p:
            first = dev.review(sent)
            assert first["answer"] == answer["answer"] and first["source"] == answer["source"]
            # A ticket with a different verb, including the view handle, cannot authorize publication.
            dev.tap(first["ticket"], "send")
            assert source.post("letters/" + sent["id"] + "/read").json()["answer"] is None
            for route in ("/status", "/api/v1/personal", "/diagnostics", "/device"):
                conn = HTTPConnection("127.0.0.1", dev.port, timeout=2)
                try:
                    conn.request("GET", route)
                    raw = conn.getresponse().read().decode()
                    assert all(
                        term not in raw
                        for term in (first["send"], first["ticket"], "Private response", sent["id"])
                    )
                finally:
                    conn.close()
            dev.store.write_live_snapshot(tmp_path / "screen.json")
            assert "Private response" not in (tmp_path / "screen.json").read_text("utf8")
            replacement = desk.run("reply", **{**answer, "answer": "Replacement only"})
            assert "error" in desk.confirm(preview)
            dev.tap(first["send"], "send")
            dev.wait(
                lambda: dev.row(sent).get("op", {}).get("ticket") not in (first["ticket"], None)
            )
            second = dev.review(sent)
            assert second["answer"] == "Replacement only" and second["send"] != first["send"]
            assert source.post("letters/" + sent["id"] + "/read").json()["answer"] is None
            dev.tap(second["send"], "close")
            assert "review" not in dev.frame["team"]["feed"]
            dev.tap(second["send"], "send")
            third = dev.review(sent)
            assert third["send"] != second["send"]
            dev.tap(third["send"], "send", repeat=3)
            dev.wait(lambda: dev.row(sent)["stage"] == "replied")
            assert p.poll() is None
            result = source.post("letters/" + sent["id"] + "/read").json()
            assert result["answer"] == "Replacement only" and result["source"] == "refs"
            assert result["version"] == item["version"] + 1
            assert "error" in desk.confirm(replacement)
            assert not desk.command("control", "off")["enabled"]
            assert p.wait(timeout=5) == 0 and not p.stderr.read()


@requires_bridge
def test_cancellation_and_revoke_never_wake(tmp_path, lab, people):
    desk, source, _, sent, profile = setup(tmp_path, lab, people)
    assert desk.command("control", "on")["enabled"]
    with screen_bridge(REPO, desk, [profile]) as dev, listener(desk, profile) as p:
        ticket = dev.button(sent, "start")
        source.post(
            f"plugin/{sent['id']}/decide", json={"action": "cancel", "version": sent["version"]}
        ).raise_for_status()
        dev.tap(ticket, "start")
        dev.wait(lambda: dev.row(sent)["stage"] == "cancelled")
        assert p.poll() is None
        assert not desk.command("control", "off")["enabled"]
        assert p.wait(timeout=4) == 0 and p.stderr.read() == b""


@requires_bridge
def test_notice_leaves_hardware_grant_intact_and_rechecks_before_waking(tmp_path, lab, people):
    desk, source, _, sent, profile = setup(tmp_path, lab, people)
    assert desk.command("control", "on")["enabled"]
    assert desk.command("watch", "on")["enabled"]
    # Simulate the checkpoint of a listener already watching an empty inbox.
    state = next((desk.home / "plugin").glob("*/watch/*.json"))
    state.write_text(json.dumps({**json.loads(state.read_bytes()), "cursor": "0"}), encoding="utf8")
    grant = next((desk.home / "plugin").glob("*/control/*.json"))
    permission = grant.read_bytes()
    with screen_bridge(REPO, desk, [profile]) as dev:
        with listener(desk, profile) as idle:
            handle = dev.button(sent, "start")
            assert idle.poll() is None
            source.post(
                f"plugin/{sent['id']}/decide", json={"action": "cancel", "version": 2}
            ).raise_for_status()
            dev.tap(handle, "start")
            dev.wait(lambda: dev.row(sent)["stage"] == "cancelled")
            assert idle.wait(timeout=20) == 2
            text = idle.stderr.read().decode()
            assert "HUB_NOTICE" in text and "撤回" in text and "新问题" not in text
            assert "HUB_WAKE" not in text and grant.read_bytes() == permission
        assert desk.command("control")["enabled"]
        assert not desk.command("control", "off")["enabled"]
        assert not grant.exists() and desk.command("watch")["registered"]


@requires_bridge
def test_partial_plugin_update_preserves_existing_touch_flow(tmp_path, lab, people, monkeypatch):
    # 0.8 Bridge only verifies the entry points it knows. A missing 0.9
    # enhancement must not prevent the previously supported hooks loading.
    partial = tmp_path / "partial"
    shutil.copytree(HOOK.parents[1], partial, ignore=shutil.ignore_patterns("watch.mjs"))
    entry = partial / "bin" / "entry.mjs"
    monkeypatch.setattr("test_native_plugin.HOOK", entry)
    monkeypatch.setattr("test_desk_control.HOOK", entry)
    desk, source, _, sent, profile = setup(tmp_path, lab, people)
    assert "完整" in desk.command("watch")["error"]
    assert desk.command("control", "on")["enabled"]
    with screen_bridge(REPO, desk, [profile]) as dev, listener(desk, profile) as idle:
        dev.tap(dev.button(sent, "start"), "start")
        dev.wait(lambda: idle.poll() is not None)
        assert idle.returncode == 2
        assert idle.stderr.read().decode().startswith("HUB_WAKE " + sent["id"])
        assert source.get(f"plugin/{sent['id']}/envelope").json()["state"] == "accepted"


@requires_bridge
def test_real_touch_wake_review_send(tmp_path, lab, people, monkeypatch):
    """Unmocked pair, Hub/Bridge HTTP, hooks, live parser, LVGL input, one release."""
    monkeypatch.setenv("TEAM_HUB_ALLOW_MODEL_CONTEXT", "1")
    if not os.getenv("TEAM_HUB_DESK_TOUCH"):
        pytest.skip("set TEAM_HUB_DESK_TOUCH to hub-device-tests executable")
    desk, source, work, sent, profile = setup(tmp_path, lab, people)
    assert desk.command("control", "on")["enabled"]
    url = "letters/" + sent["id"]
    with (
        screen_bridge(REPO, desk, [profile]) as dev,
        lvgl(os.environ["TEAM_HUB_DESK_TOUCH"]) as touch,
    ):
        with listener(desk, profile) as idle:
            h = dev.button(sent, "start")
            touch.select(dev, sent)
            touch.press(dev, h, "start")
            dev.wait(lambda: idle.poll() is not None)
            notice = idle.stderr.read().decode()
            assert idle.returncode == 2 and "HUB_WAKE" in notice
        turn = desk.notify(notice)
        item = desk.model(turn, "read", letter_id=sent["id"])["letter"]
        assert item["question"] == work["question"]
        text = "第 1 页\n" * 7 + "第 2 页"
        draft = desk.model(
            turn,
            "reply",
            letter_id=sent["id"],
            version=item["version"],
            answer=text,
            source="验收记录",
        )
        assert draft["local_preview"]
        dev.tick(refresh=True)
        with listener(desk, profile):
            h = dev.button(sent, "review")
            touch.select(dev, sent)
            touch.press(dev, h, "review")
            view = dev.wait(lambda: dev.frame["team"]["feed"].get("review"))
            touch.show(dev)
            assert view["answer"] == text and view["source"] == "验收记录"
            touch.tap(230, 240)
            touch.tap(391, 240)
            touch.tap(230, 240)
            touch.tap(391, 240)
            touch.tap(391, 240)
            assert source.post(url + "/read").json()["answer"] is None
            touch.press(dev, view["send"], "send", 230, 240)
            dev.wait(lambda: dev.row(sent)["stage"] == "replied")
            delivered = source.post(url + "/read").json()
            assert (delivered["answer"], delivered["source"]) == (text, view["source"])
            assert delivered["version"] == item["version"] + 1


@requires_bridge
def test_busy_user_turn_hands_one_tap_to_stop(tmp_path, lab, people, monkeypatch):
    monkeypatch.setenv("CLAUDE_CODE_ENTRYPOINT", "cli")
    desk, source, _, sent, profile = setup(tmp_path, lab, people)
    assert desk.command("control", "on")["enabled"]
    with (
        screen_bridge(REPO, desk, [profile]) as dev,
        listener(desk, profile, "SessionStart") as first,
    ):
        dev.button(sent, "start")
        desk.hook(
            {
                "hook_event_name": "UserPromptSubmit",
                "prompt": "ordinary work",
                "prompt_id": str(uuid.uuid4()),
            }
        )
        h = dev.button(sent, "queue")
        dev.tap(h, "start")
        dev.wait(lambda: dev.row(sent).get("op", {}).get("action") == "queued")
        assert first.poll() is None
        assert source.get(f"plugin/{sent['id']}/envelope").json()["state"] == "open"
        with listener(desk, profile) as idle:
            dev.wait(lambda: idle.poll() is not None)
            assert idle.returncode == 2 and idle.stderr.read().startswith(
                ("HUB_WAKE " + sent["id"]).encode()
            )
            assert first.wait(timeout=6) == 0
        assert source.get(f"plugin/{sent['id']}/envelope").json()["state"] == "accepted"


@requires_bridge
def test_failed_publish_requires_new_review_and_live_permission(tmp_path, lab, people, monkeypatch):
    desk, source, _, sent, profile = setup(tmp_path, lab, people)
    key = sent["id"]
    assert desk.command("control", "on")["enabled"]
    accept = desk.run("accept", letter_id=key, version=sent["version"])
    assert desk.confirm(accept)["state"] == "accepted"
    item = desk.run("read", letter_id=key)["letter"]
    body = {"answer": "Review before retry.", "source": "Notes"}
    assert desk.run("reply", letter_id=key, version=item["version"], **body)["local_preview"]
    attempts = 0
    save = letters.save_answer

    def temporary_outage(*args, **kwargs):
        nonlocal attempts
        attempts += 1
        if attempts == 1:
            raise HTTPException(429, "Rate limited before commit")
        return save(*args, **kwargs)

    monkeypatch.setattr(letters, "save_answer", temporary_outage)
    with screen_bridge(REPO, desk, [profile]) as dev:
        with listener(desk, profile) as p:
            first = dev.review(sent)
            dev.tap(first["send"], "send", repeat=2)
            second = dev.review(sent)
            assert second["send"] != first["send"] and second["answer"] == body["answer"]
            dev.tap(first["send"], "send")
            assert (
                attempts == 1 and source.post("letters/" + key + "/read").json()["answer"] is None
            )
            assert not desk.command("control", "off")["enabled"]
            assert p.wait(timeout=5) == 0
            dev.tap(second["send"], "send")
            dev.wait(lambda: "op" not in dev.row(sent))
            assert "review" not in dev.frame["team"]["feed"]
            assert (
                attempts == 1 and source.post("letters/" + key + "/read").json()["answer"] is None
            )

        assert desk.command("control", "on")["enabled"]
        with listener(desk, profile):
            third = dev.review(sent)
            assert third["send"] not in {first["send"], second["send"]}
            assert all(third[k] == v for k, v in body.items())
            dev.tap(third["send"], "send", repeat=3)
            dev.wait(lambda: dev.row(sent)["stage"] == "replied")
            result = source.post("letters/" + key + "/read").json()
            assert attempts == 2 and all(result[k] == v for k, v in body.items())
