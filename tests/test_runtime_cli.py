"""Optional stricter checks with a disposable Windows Claude Code profile.

Only the Skill tool, an empty project, synthetic users, loopback Hub and local fake
model are used. Existing CLI settings and credentials are not read by the harness.
Opt in as for tests/test_interactive_desk.py.
"""

import json
import os
import shutil
import subprocess
import tempfile
import time
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest
from test_agents import CARD, session, task
from test_claude_cli import (
    CLI,
    fake_model,  # noqa: F401
)
from test_guard_cli import PLUGIN, setup
from test_guardrails import skill
from test_handoff import await_button, offer
from test_interactive_desk import profile, terminal, wait
from test_isolation_cli import gateway, reviewer
from test_isolation_client import plugin as isolated_plugin  # noqa: F401
from test_live_modes import select
from test_native_plugin import NODE, Desk
from test_plugin import pair

pytestmark = pytest.mark.skipif(
    os.name != "nt" or not CLI or not NODE or os.getenv("TEAM_HUB_INTERACTIVE") != "1",
    reason="Needs Windows, explicit CLI path, Node and opt-in for ConPTY",
)

QUESTION = "SyntheticQuestionMarker48"
NOTE = "SyntheticPrivateMarker97"
LOCAL = "SyntheticWorkMarker52"


@pytest.fixture
def context(lab, people, fake_model, monkeypatch):  # noqa: F811
    assert Path(CLI).is_absolute() and Path(CLI).is_file()
    assert lab.url.startswith("http://127.0.0.1:")
    with tempfile.TemporaryDirectory(prefix="desk-wake-", ignore_cleanup_errors=True) as tmp:
        root = Path(tmp)
        _, alice, bob = people
        desk = Desk(root, "review")
        env = profile(root / "profile", desk)
        setup(env, fake_model)
        assert env["ANTHROPIC_BASE_URL"] == f"http://127.0.0.1:{fake_model.server_port}"
        monkeypatch.setenv("AGENT_DESK_SESSION", "off")
        monkeypatch.setenv("CLAUDE_CONFIG_DIR", env["CLAUDE_CONFIG_DIR"])
        desk.pair(lab, bob)
        role = desk.confirm(desk.run("create", **CARD, instructions=NOTE))["role"]
        desk.command("watch", "off")
        sender = session(lab, pair(lab, alice)["token"], "a" * 64)
        body = {**task(role), "question": QUESTION}
        key = sender.post("plugin/send", json=body).raise_for_status().json()["id"]
        yield root, desk, bob, sender, key, env, fake_model


def invoke(env, desk, prompt, *, resume=False, plugin=PLUGIN, sid=None, allow_skill=False):
    assert env["ANTHROPIC_BASE_URL"].startswith("http://127.0.0.1:")
    result = subprocess.run(
        [
            CLI,
            "-p",
            prompt,
            "--resume" if resume else "--session-id",
            sid or desk.sid,
            "--setting-sources",
            "user",
            "--strict-mcp-config",
            "--plugin-dir",
            str(plugin),
            "--tools",
            "Skill",
            *(["--allowedTools", "Skill"] if allow_skill else []),
            "--permission-mode",
            "default",
            "--max-turns",
            "7" if allow_skill else "5",
        ],
        env=env,
        cwd=desk.root,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=60,
    )
    assert result.returncode == 0, "Isolated CLI did not finish successfully"


def messages(req):
    return json.dumps(req.get("messages", []), ensure_ascii=False)


def request(server, op, **args):
    server.tool = "Skill"
    server.use_id = "toolu_" + uuid.uuid4().hex
    server.result = None
    server.params = skill(op, **args)


@pytest.mark.parametrize("mode", ["status", "stop", "resume"])
def test_pure_control_turn_deferred_read(context, mode):
    from test_isolation_cli import control_turn

    _, desk, _, sender, key, env, model = context
    if mode == "resume":
        assert desk.command("control", "stop")["stopped"]
    assert control_turn(env, desk, PLUGIN, mode, model)["stopped"] == (mode == "stop")
    assert not sender.get("letters/" + key).raise_for_status().json()["picked_at"]


def test_default_permissions_do_not_imply_read_consent(context):
    """No --allowedTools or prior knowledge of a letter ID in the model."""
    _, desk, _, sender, key, env, model = context
    accepted = desk.confirm(desk.run("accept", letter_id=key, version=2))
    assert accepted["state"] == "accepted"
    assert not sender.get("letters/" + key).raise_for_status().json()["picked_at"]
    seen = []

    def dispatch(req, server):
        server.tool = ""
        text = messages(req)
        if LOCAL not in text:
            return
        seen.append((key in text, QUESTION in text, NOTE in text))
        if len(seen) == 1:
            request(server, "inbox")
        elif len(seen) == 2:
            items = (getattr(server, "desk_result", None) or {}).get("items", [])
            if items:
                request(server, "read", letter_id=items[0]["id"])

    model.dispatch = dispatch
    invoke(env, desk, LOCAL)
    assert seen and not any(seen[0]), "Expected an unrelated initial prompt"
    opened = bool(sender.get("letters/" + key).raise_for_status().json()["picked_at"])
    assert not opened and all(not (body or note) for _, body, note in seen), (
        "An ordinary turn could locate and open an accepted question without read consent"
    )


@pytest.mark.parametrize("after_preview", [False, True])
def test_three_denials_end_an_automatic_turn(context, after_preview):
    """A pre-approved Skill cannot keep the main loop going after the third denial."""
    _, desk, _, sender, key, env, model = context
    env["TEAM_HUB_ALLOW_MODEL_CONTEXT"] = "1"
    attempts = []

    def dispatch(req, server):
        server.tool = ""
        if key in messages(req):
            attempts.append(True)
            if after_preview and len(attempts) == 1:
                request(server, "reply", letter_id=key, version=3, answer="Review only")
            elif len(attempts) <= 5:
                request(server, "inbox")

    model.dispatch = dispatch
    invoke(env, desk, "/hub:control start " + key, allow_skill=True)
    assert len(attempts) == 3 + int(after_preview)
    scopes = [
        json.loads(path.read_bytes())
        for path in desk.home.glob("plugin/turns/*/*.json")
        if path.name != "restricted.json"
    ]
    assert any(s["phase"] == "closed" and len(s.get("denials", [])) == 3 for s in scopes)
    letter = sender.post("letters/" + key + "/read").raise_for_status().json()
    assert letter["picked_at"] and letter["answer"] is None
    assert len(list(desk.home.glob("plugin/*/drafts/*/*.json"))) == int(after_preview)


@pytest.mark.parametrize("switch_profile", [False, True], ids=["ordinary", "isolated"])
def test_resume_does_not_replay_private_material(context, switch_profile, isolated_plugin):  # noqa: F811
    root, desk, _, sender, key, env, model = context
    seen = []

    def dispatch(req, server):
        server.tool = ""
        text = messages(req)
        seen.append((LOCAL in text, QUESTION in text, NOTE in text))

    model.dispatch = dispatch
    invoke(env, desk, "/hub:control start " + key)
    assert sender.get("letters/" + key).raise_for_status().json()["picked_at"]
    if switch_profile:
        env["TEAM_HUB_ISOLATED_HOME"] = str(root / "separate-profile")
    invoke(env, desk, LOCAL, resume=True, plugin=isolated_plugin if switch_profile else PLUGIN)
    assert any(resume for resume, _, _ in seen), "Resume must reach the local fake model"
    assert not any(question or notes for _, question, notes in seen)
    records = list(Path(env["CLAUDE_CONFIG_DIR"]).rglob("*.jsonl"))
    assert records
    for path in records:
        raw = path.read_text(encoding="utf8")
        assert QUESTION not in raw and NOTE not in raw


def test_web_mode_switches_on_same_cli_session_connection_and_plugin(context):
    _, desk, bob, sender, key, env, model = context
    connection = desk.home / "plugin" / "connection.json"
    original = connection.read_bytes()
    hook = SimpleNamespace(plugin=PLUGIN, env=env, desk=desk, bob=bob, config=json.loads(original))
    seen = []
    normal = "SyntheticReturnToDevelopment101"
    private = (QUESTION, NOTE, hook.config["token"], "私有分页问题")

    def dispatch(req, server):
        server.tool = ""
        text = messages(req)
        seen.append((normal in text, any(marker in text for marker in private)))

    model.dispatch = dispatch
    # No CLI config or plugin path change, even on --resume. Only the web
    # account policy and the independently approved review terminal change.
    invoke(env, desk, LOCAL)
    assert select(bob, "isolated")["mode"] == "isolated"
    with gateway() as server, reviewer(hook, server) as (_, _, view):
        invoke(env, desk, "/hub:control start " + key, resume=True)
        wait(lambda: QUESTION in view())
        assert sender.get("letters/" + key).raise_for_status().json()["picked_at"]
        assert select(bob, "ordinary")["mode"] == "ordinary"
        wait(lambda: "本次审核已停止" in view(), 12)
    invoke(env, desk, normal, resume=True)
    invoke(env, desk, "/hub:control status", resume=True)
    assert connection.read_bytes() == original
    assert bob.get(f"letters/{key}").json()["delivery_hold"] == "isolation_required"
    assert any(resumed for resumed, _ in seen) and not any(leak for _, leak in seen)
    for path in Path(env["CLAUDE_CONFIG_DIR"]).rglob("*.jsonl"):
        assert not any(marker in path.read_text(encoding="utf8") for marker in private)


def test_clear_retires_the_web_offer_after_one_lease(context):
    """The web action must expire even though the CLI parent remains alive."""
    root, desk, bob, sender, key, env, model = context
    marker = root / "new-session.flag"
    script = root / "observe.mjs"
    script.write_text(
        "import fs from 'node:fs'; const e=JSON.parse(fs.readFileSync(0,'utf8'));"
        "if (e.source==='clear' && e.session_id && e.session_id!==process.argv[3])"
        " fs.writeFileSync(process.argv[2],'ok');",
        encoding="utf8",
    )
    observer = {
        "type": "command",
        "command": "node",
        "args": [str(script), str(marker), desk.sid],
        "timeout": 4,
    }
    (Path(env["CLAUDE_CONFIG_DIR"]) / "settings.json").write_text(
        json.dumps({"hooks": {"SessionStart": [{"hooks": [observer]}]}}), encoding="utf8"
    )
    fresh = []

    def dispatch(req, server):
        server.tool = ""
        if LOCAL in messages(req):
            fresh.append(True)

    model.dispatch = dispatch
    with terminal(desk, env, PLUGIN) as proc:
        wait(lambda: (getattr(model, "desk_result", None) or {}).get("web") is True)
        await_button(bob, key)
        for text in ("/clear", LOCAL):
            time.sleep(1 if text == "/clear" else 3)
            proc.write(text)
            time.sleep(0.5)
            proc.write("\r")
        wait(lambda: bool(fresh) and marker.is_file(), 20)
        time.sleep(24)
        assert sender.get("letters/" + key).raise_for_status().json()["state"] == "open"
        assert not offer(bob, key), "An old browser action is still advertised after /clear"


def test_missing_rule_file_does_not_expose_a_blocked_input(context):
    root, desk, _, _, _, env, model = context
    marker = "SyntheticRestrictedWord38"
    (desk.home / "plugin" / "private-terms.txt").write_text(marker, encoding="utf8")
    partial = root / "partial" / "hub"
    shutil.copytree(PLUGIN, partial, ignore=shutil.ignore_patterns("sensitive.json"))
    sent = []

    def dispatch(req, server):
        server.tool = ""
        if marker in messages(req):
            sent.append(True)

    model.dispatch = dispatch
    for pkg in (PLUGIN, partial):
        sent.clear()
        # A protective rejection may intentionally return a nonzero status.
        proc = subprocess.run(
            [
                CLI,
                "-p",
                "/hub:delegate " + marker,
                "--session-id",
                str(uuid.uuid4()),
                "--setting-sources",
                "user",
                "--strict-mcp-config",
                "--plugin-dir",
                str(pkg),
                "--tools",
                "Skill",
                "--max-turns",
                "2",
            ],
            env=env,
            cwd=desk.root,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=60,
        )
        if pkg == PLUGIN:
            assert "已拦截" in (proc.stdout + proc.stderr).decode("utf8", "replace"), (
                "Missing healthy control"
            )
        assert not sent, "The local restricted marker reached the fake model"


def test_expansion_timeout_blocks_affected_command_only(context):
    root, desk, _, _, _, env, model = context
    partial = root / "timeout" / "hub"
    shutil.copytree(PLUGIN, partial)
    config = partial / "hooks" / "hooks.json"
    hooks = json.loads(config.read_bytes())
    entry = hooks["hooks"]["UserPromptExpansion"][0]["hooks"][0]
    assert entry["onFailure"] == "block"
    # Replace only the slow expansion command. Submit should allow this
    # synthetic phrase, leaving the actual host failure policy under test.
    entry["timeout"] = 1
    entry["args"] = ["-e", "process.stdin.resume();setTimeout(()=>{},4500)"]
    config.write_text(json.dumps(hooks), encoding="utf8")
    marker = "SyntheticTimeoutKeyword"
    observed = []

    def dispatch(req, server):
        server.tool = ""
        observed.append((marker in messages(req), LOCAL in messages(req)))

    model.dispatch = dispatch
    proc = subprocess.run(
        [
            CLI,
            "-p",
            "/hub:delegate " + marker,
            "--session-id",
            str(uuid.uuid4()),
            "--setting-sources",
            "user",
            "--strict-mcp-config",
            "--plugin-dir",
            str(partial),
            "--tools",
            "Skill",
            "--max-turns",
            "2",
        ],
        cwd=desk.root,
        env=env,
        capture_output=True,
        stdin=subprocess.DEVNULL,
        timeout=40,
    )
    assert proc.stdout or proc.stderr
    assert not any(protected for protected, _ in observed)
    invoke(env, desk, LOCAL, plugin=partial, sid=str(uuid.uuid4()))
    assert any(ordinary for _, ordinary in observed)
