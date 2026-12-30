"""A browser-to-reader handoff in a disposable Claude CLI and its resumed session."""

import json
import os
from pathlib import Path

import pytest
from test_claude_cli import CLI, fake_model  # noqa: F401
from test_guard_cli import PLUGIN
from test_handoff import await_button, click
from test_interactive_desk import terminal, wait
from test_native_plugin import NODE
from test_private_reader import reading
from test_runtime_cli import NOTE, QUESTION, context, invoke, request  # noqa: F401

pytestmark = pytest.mark.skipif(
    os.name != "nt" or not CLI or not NODE or os.getenv("TEAM_HUB_INTERACTIVE") != "1",
    reason="Needs Windows, explicit CLI path, Node and opt-in for ConPTY",
)


def test_web_handoff_default_reader_has_no_body_in_model_or_resume(context):  # noqa: F811
    _, desk, bob, sender, key, env, model = context
    env.pop("TEAM_HUB_ALLOW_MODEL_CONTEXT", None)
    phases = []
    leaked = []
    resumed = "LocalFollowupAfterBrowserPickup"

    def dispatch(req, server):
        server.tool = ""
        data = json.dumps(req, ensure_ascii=False)
        if QUESTION in data or NOTE in data:
            leaked.append("model")
        if resumed in data:
            phases.append("resume")
        elif "HUB_WAKE " + key in data:
            if not phases:
                phases.append("read")
                request(server, "read", letter_id=key)
            elif "receipt" not in phases and (getattr(server, "desk_result", None) or {}).get(
                "local_read"
            ):
                phases.append("receipt")

    model.dispatch = dispatch
    with terminal(desk, env, PLUGIN):
        wait(lambda: (getattr(model, "desk_result", None) or {}).get("web") is True)
        with reading(desk, env, key) as view:
            click(bob, key, await_button(bob, key)).raise_for_status()
            wait(lambda: "receipt" in phases, 25)
            wait(lambda: QUESTION in view(), 5)
            assert NOTE not in view()
            assert model.desk_result["displayed"] and not model.desk_result["local_instructions"]
            row = sender.get(f"plugin/{key}/envelope").raise_for_status().json()
            assert row["picked_at"] and row["state"] == "accepted"
            assert not list(desk.home.glob("plugin/*/drafts/*/*.json"))
    invoke(env, desk, resumed, resume=True)
    assert phases[:2] == ["read", "receipt"] and "resume" in phases
    assert not leaked
    files = list(Path(env["CLAUDE_CONFIG_DIR"]).rglob("*.jsonl"))
    assert files
    for path in files:
        text = path.read_text(encoding="utf8")
        assert QUESTION not in text and NOTE not in text
    assert not list((desk.home / "plugin/readers").glob("*.json"))
    assert not sender.post(f"letters/{key}/read").json()["answer"]
