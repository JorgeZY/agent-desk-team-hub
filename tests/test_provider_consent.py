"""Exercise the real reviewer and its permission-denied worker, never a real provider."""

import asyncio
import json
import subprocess

import conftest
import pytest
from test_isolation_client import NOTE, QUESTION, Hook, broker, plugin  # noqa: F401
from test_isolation_server import Reviewer
from test_live_modes import select
from test_native_plugin import NODE


@pytest.fixture
def dispatch(monkeypatch):
    """Order a real policy change after the transaction, before the reviewer gets its response."""
    state = {"seen": []}
    create_app = conftest.create_app

    def factory(*args, **kwargs):
        app = create_app(*args, **kwargs)

        @app.middleware("http")
        async def between(request, call_next):
            if request.url.path != "/api/v1/isolation/action":
                return await call_next(request)
            op = json.loads((await request.json())["payload"])["op"]
            response = await call_next(request)
            if op in ("authorize_model", "redeem_model"):
                state["seen"].append((op, response.status_code))
                if op in state:
                    await asyncio.to_thread(state.pop(op))
            return response

        return app

    monkeypatch.setattr(conftest, "create_app", factory)
    return state


@pytest.mark.parametrize(
    "change",
    [
        "none",
        "decline",
        "peer",
        "roundtrip",
        "new_draft",
        "other_connection",
        "withdraw",
        "in_transit_peer",
        "in_transit_roundtrip",
        "in_transit_draft",
        "final_terms",
        "final_stop",
    ],
)
def test_model_call_requires_current_consent_and_current_authority(
    change,
    dispatch,
    lab,
    people,
    tmp_path,
    plugin,  # noqa: F811
    monkeypatch,
):
    if (
        not NODE
        or subprocess.run(
            [NODE, "-e", "process.exit(+!process.allowedNodeEnvironmentFlags.has('--allow-net'))"]
        ).returncode
    ):
        pytest.skip("Provider requires Node with network denial")
    _, alice, bob = people
    select(alice, "isolated")
    select(bob, "isolated")
    hook = Hook(lab, people, plugin, tmp_path, monkeypatch)
    log = tmp_path / "provider.jsonl"
    hook.env["TEST_PROVIDER_CALLS"] = str(log)
    with broker(hook) as (send, expect):
        assert hook.command("control", "start " + hook.letter) == "review_terminal"
        expect("ask", "OpenRouter")
        send("ai")
        preview = expect("confirm", "OpenRouter")
        assert QUESTION in str(preview) and NOTE not in str(preview)
        target = dict(agent=hook.card["agent_id"], frozen=1, letter=hook.letter)
        if change in ("peer", "roundtrip"):
            select(alice, "ordinary")
            if change == "roundtrip":
                select(alice, "isolated")
        if change == "withdraw":
            hook.sender.act("cancel", {"version": 3}, peer=hook.receiver.member, **target)
        if change in ("new_draft", "other_connection"):
            other = hook.receiver
            if change == "other_connection":
                other = Reviewer(lab, bob, proof=hook.receiver.proof)
            other.act("draft", {"version": 3}, peer=hook.sender.member, active=1, **target)

        def change_before_use():
            assert not log.exists()
            if change == "in_transit_draft":
                replacement = Reviewer(lab, bob, proof=hook.receiver.proof)
                replacement.act(
                    "draft", {"version": 3}, peer=hook.sender.member, active=1, **target
                )
            elif change == "final_terms":
                (hook.home / "private-terms.txt").write_text(QUESTION, "utf8")
            elif change == "final_stop":
                assert hook.command("control", "stop") == "stopped"
            else:
                select(alice, "ordinary")
                if change == "in_transit_roundtrip":
                    select(alice, "isolated")
            dispatch["changed"] = True

        if change.startswith("in_transit_"):
            dispatch["authorize_model"] = change_before_use
        if change.startswith("final_"):
            dispatch["redeem_model"] = change_before_use
        assert not log.exists()
        send(change != "decline")
        if change == "none":
            assert expect("confirm", "核对最终")["body"]["answer"] == "Synthetic"
            send(False)
        elif change == "final_stop":
            expect("rejected")
        else:
            expect("ask", "手写答复")
            send("")
        expect("done")
    if change.startswith(("in_transit_", "final_")):
        assert dispatch["changed"]
    if change.startswith("in_transit_"):
        assert dispatch["seen"] == [("authorize_model", 200), ("redeem_model", 409)]
    if change == "none" or change.startswith("final_"):
        assert dispatch["seen"] == [("authorize_model", 200), ("redeem_model", 200)]
    calls = [json.loads(row) for row in log.read_bytes().splitlines()] if log.exists() else []
    assert calls == (
        [{"question": True, "private": False, "tools": False}] if change == "none" else []
    )
    expected = "cancelled" if change == "withdraw" else "accepted"
    assert bob.get("letters/" + hook.letter).json()["state"] == expected
    assert not (hook.folder / "isolated-pending" / (hook.tag + ".json")).exists()
