"""A prior acceptance grants neither a model turn nor implicit access to an isolated letter."""

import json
import uuid

import pytest
from test_claude_cli import CLI, fake_model  # noqa: F401
from test_guard_cli import setup
from test_guardrails import skill
from test_isolation_cli import invoke
from test_isolation_client import (
    NODE,
    NOTE,
    QUESTION,
    broker,
    hook,  # noqa: F401
    plugin,  # noqa: F401
)
from test_isolation_server import strict_hub  # noqa: F401
from test_runtime_cli import LOCAL, request

from hub import letters, models
from hub.db import digest
from hub.plugin import routed
from hub.security import Principal

pytestmark = pytest.mark.skipif(not NODE, reason="requires Node.js")


@pytest.fixture
def accepted_mail(hook, strict_hub):  # noqa: F811
    # A legacy plugin cannot accept an isolated letter after a profile change.
    app = strict_hub[0]
    app.protected = frozenset()
    try:
        result = hook.receiver.api.post(
            "plugin/" + hook.letter + "/decide", json={"action": "accept", "version": 2}
        )
        assert result.status_code == 404
    finally:
        app.protected = None
    assert hook.envelope()["state"] == "open"
    # Recreate accepted-but-unread using the production transition on the
    # exact protected route, without disclosing the letter to any plugin.
    owner = hook.receiver
    actor = Principal(
        owner.member,
        False,
        "agent",
        owner.grant["connection"],
        digest(owner.proof),
        "plugin",
        protected=app.protected,
    )
    with hook.lab.store.connect(write=True) as db:
        row = routed(db, actor, hook.letter, "recipient")
        letters.apply_transition(db, actor, row, models.Action(action="accept", version=2))
    assert hook.envelope()["state"] == "accepted"
    assert not hook.envelope()["picked_at"]
    assert hook.receiver.api.get("plugin/inbox").status_code == 403
    return hook


@pytest.mark.parametrize("mode", ["ordinary", "progress", "different_letter"])
def test_private_mail_stays_unread_without_explicit_open(accepted_mail, mode):
    h = accepted_mail
    with broker(h) as (send, expect):
        if mode == "ordinary":
            h.prompt = str(uuid.uuid4())
            assert h.event("UserPromptSubmit", prompt=LOCAL, prompt_id=h.prompt) == {}
        elif mode == "progress":
            assert h.command("inbox") == "review_terminal"
            rows = expect("label", "信封")
            assert any(x["id"] == h.letter and x["state"] == "accepted" for x in rows)
            assert QUESTION not in json.dumps(rows)
            expect("ask", "婉拒")
            send("")
            expect("done")
        else:
            other = h.sender.send(h.card, question="OtherSyntheticMail441")
            assert h.command("control", "start " + other) == "review_terminal"
            assert expect("label", "来信")["question"] == "OtherSyntheticMail441"
            expect("ask", "手写")
            send("")
            expect("done")
        denied = h.event(
            "PreToolUse",
            prompt_id=h.prompt,
            tool_name="Skill",
            tool_input=skill("read", letter_id=h.letter),
        )
        assert denied["hookSpecificOutput"]["permissionDecision"] == "deny"
        assert not h.envelope()["picked_at"]


@pytest.mark.skipif(not CLI, reason="set TEAM_HUB_CLAUDE_BIN")
def test_ordinary_cli_no_autonomous_read(accepted_mail, fake_model):  # noqa: F811
    h = accepted_mail
    setup(h.env, fake_model)
    seen = []

    def dispatch(req, server):
        server.tool = ""
        text = json.dumps(req.get("messages", []), ensure_ascii=False)
        if LOCAL not in text:
            return
        seen.append(any(marker in text for marker in (h.letter, QUESTION, NOTE)))
        if len(seen) == 1:
            request(server, "inbox")

    fake_model.dispatch = dispatch
    with broker(h):
        invoke(h.env, h.desk, LOCAL, package=h.plugin)
    assert seen and not any(seen)
    assert not h.envelope()["picked_at"]
