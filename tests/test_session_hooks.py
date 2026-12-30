"""The default hub plugin without account pairing or any user-level hook registration."""

import json
import os
import re
import shutil
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace

import pytest
from desk_screen import screen_bridge

REPO = os.getenv("TEAM_HUB_DESK_REPO")
NODE = shutil.which("node")
ROOT = Path(__file__).parents[1] / "plugins/hub"
HOOKS = json.loads((ROOT / "hooks/hooks.json").read_bytes())["hooks"]
INTERACTIVE = b"DESK/1 PSRAM=1 LIVE=1 INTERACTION=1\n"
SID = str(uuid.uuid4())
TURN = str(uuid.uuid4())
SHELL = {"tool_name": "Bash", "tool_input": {"command": "echo LOCAL_ONLY"}}
ASK = {
    "tool_name": "AskUserQuestion",
    "tool_use_id": "ask_test",
    "tool_input": {
        "questions": [
            {
                "question": "选择颜色",
                "header": "配色",
                "multiSelect": False,
                "options": [
                    {"label": "青色", "description": "海水"},
                    {"label": "红色", "description": "苹果"},
                ],
            }
        ]
    },
}


def handlers(event, tool="", *, guard=False):
    return [
        h
        for group in HOOKS.get(event, [])
        if re.search(group.get("matcher", ""), tool)
        for h in group["hooks"]
        if ("bin/guard.mjs" in h["args"][0]) == guard
    ]


def test_exact_hook_budget_and_filters():
    assert sum(len(g["hooks"]) for groups in HOOKS.values() for g in groups) == 15
    for tool in ("Read", "Write", "Bash", "Skill", "AskUserQuestion", "mcp__test__Read", "Other"):
        (gate,) = handlers("PreToolUse", tool, guard=True)
        assert not gate.get("async") and gate["onFailure"] == "block"
    assert not set(HOOKS) & {
        "SubagentStart",
        "SubagentStop",
        "PreCompact",
        "PostCompact",
        "Notification",
    }
    assert handlers("UserPromptExpansion", "hub:delegate")[0]["onFailure"] == "block"
    assert not handlers("UserPromptSubmit")[0].get("onFailure")
    assert not handlers("StopFailure")[0].get("async")
    start, _ = handlers("SessionStart")
    assert "bin/start.mjs" in start["args"][0] and not start.get("async")
    for event in ("SessionStart", "Stop"):
        hook = handlers(event)[-1]
        assert hook["asyncRewake"] and "wake.mjs" in hook["args"][0]
    for tool in ("Read", "Write", "Edit", "Bash", "PowerShell", "AskUserQuestion"):
        asking = tool == "AskUserQuestion"
        (decision,) = handlers("PreToolUse" if asking else "PermissionRequest", tool)
        assert not decision.get("async") and decision["timeout"] == 30
        for event in ("PostToolUse", "PostToolUseFailure"):
            (guard,) = handlers(event, tool)
            assert guard["async"]
    for tool in ("Grep", "Glob", "Read", "mcp__test__Read"):
        assert not handlers("PreToolUse", tool)
    for tool in ("Grep", "Glob", "mcp__test__Read", "SkillExtra", "OtherBash"):
        assert not handlers("PostToolUse", tool) and not handlers("PermissionRequest", tool)
    assert "entry.mjs" in handlers("PostToolUse", "Skill")[0]["args"][0]
    assert not handlers("SessionEnd")[0].get("async")
    assert handlers("PostToolBatch")[0]["async"]


@pytest.fixture
def local(tmp_path):
    if not NODE or not REPO:
        pytest.skip("set TEAM_HUB_DESK_REPO and install Node")
    profile = {
        "CLAUDE_CONFIG_DIR": str(tmp_path / "isolated config"),
        "TEAM_HUB_HOME": str(tmp_path / "no pairing"),
        "AGENT_DESK_SESSION": "on",
    }
    desk = SimpleNamespace(home=Path(profile["TEAM_HUB_HOME"]))
    with screen_bridge(REPO, desk, [profile]) as screen:
        screen.tick(report=INTERACTIVE)
        yield screen, profile
    # A standalone /hub:device writes only the local turn guard, never a pairing.
    assert all(
        p.is_relative_to(desk.home / "plugin/turns") for p in desk.home.rglob("*") if p.is_file()
    )


def run(profile, event, **fields):
    field = "command_name" if event == "UserPromptExpansion" else "tool_name"
    hook = handlers(event, fields.get(field, ""))[-1]
    data = {
        "session_id": SID,
        "prompt_id": TURN,
        "hook_event_name": event,
        "cwd": "E:/private-path/本地项目",
        "prompt": "NEVER_SEND",
        "last_assistant_message": "NEVER_SEND",
        "transcript_path": "NEVER_SEND",
        "tool_response": {"output": "NEVER_SEND"},
        **fields,
    }
    result = subprocess.run(
        [NODE, hook["args"][0].replace("${CLAUDE_PLUGIN_ROOT}", str(ROOT))],
        env={**os.environ, **profile},
        input=json.dumps(data, ensure_ascii=False).encode(),
        capture_output=True,
        timeout=6,
        check=True,
    )
    assert not result.stderr
    return json.loads(result.stdout)["hookSpecificOutput"] if result.stdout else None


def card(screen):
    return next(
        s
        for s in screen.store.snapshot()["sessions"]
        if s["agent"] == "claude" and s["project"] == "本地项目"
    )


def get_request(screen, count=1, timeout=4):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        screen.tick(report=INTERACTIVE)
        entries = screen.frame.get("interactions", [])
        if len(entries) == count:
            return entries
        time.sleep(0.04)
    raise AssertionError(f"expected {count} touch requests")


def touch(screen, item, response):
    screen.tick(f"interaction {item['id']} {response}\n", report=INTERACTIVE)


def test_local_lifecycle_idle_busy_error_done_end_without_hub(local):
    screen, env = local
    for event, state in [
        ("SessionStart", "idle"),
        ("UserPromptSubmit", "thinking"),
        ("StopFailure", "error"),
        ("UserPromptSubmit", "thinking"),
        ("Stop", "done"),
        ("SessionEnd", "offline"),
    ]:
        assert run(env, event, prompt_id=str(uuid.uuid4())) is None
        assert card(screen)["state"] == state
    assert not card(screen)["connected"]
    assert run(env, "SessionStart", agent_id="worker") is None
    assert not card(screen)["connected"]


def test_usb_approval_answer_handoff_and_private_snapshot(local):
    screen, env = local
    status = run(
        env,
        "UserPromptExpansion",
        prompt_id=str(uuid.uuid4()),
        command_name="hub:device",
        command_source="plugin",
        expansion_type="slash_command",
    )
    info = json.loads(status["additionalContext"].removeprefix("HUB_RESULT "))
    assert info["session_mode"] == "interaction" and info["touch_approvals"]
    assert not info["user_plugin"] and not info["claude_history"]
    assert run(env, "UserPromptSubmit") is None
    with ThreadPoolExecutor(1) as pool:
        for action in ("allow", "deny", "handoff"):
            assert run(env, "PreToolUse", **SHELL) is None
            future = pool.submit(run, env, "PermissionRequest", **SHELL)
            (item,) = get_request(screen)
            assert item["kind"] == "approval" and "LOCAL_ONLY" in item["detail"]
            assert card(screen)["state"] == "waiting"
            snapshot = json.dumps(screen.store.snapshot())
            for secret in ("LOCAL_ONLY", "NEVER_SEND", "private-path", SID, TURN):
                assert secret not in snapshot
            touch(screen, item, action)
            result = future.result()
            if action == "handoff":
                assert result is None
            else:
                assert result["decision"]["behavior"] == action
                assert card(screen)["state"] == ("working" if action == "allow" else "thinking")
            assert run(env, "PostToolBatch", tool_calls=[SHELL]) is None
            assert card(screen)["state"] == "thinking"
        future = pool.submit(run, env, "PreToolUse", **ASK)
        (item,) = get_request(screen)
        assert item["kind"] == "question"
        touch(screen, item, "answer 2")
        result = future.result()
        assert result["updatedInput"]["answers"] == {"选择颜色": "红色"}
        assert result["permissionDecision"] == "allow"
        assert run(env, "PostToolUse", **ASK) is None
        assert card(screen)["state"] == "thinking"
    assert not card(screen).get("previous_tools") and not card(screen).get("detail")


def test_pc_decision_parallel_guards_and_batch_denial(local):
    screen, env = local
    assert run(env, "UserPromptSubmit") is None
    read = {"tool_name": "Read", "tool_input": {"file_path": "E:/private-path/本地项目/a.txt"}}
    with ThreadPoolExecutor(2) as pool:
        command = pool.submit(run, env, "PermissionRequest", **SHELL)
        file = pool.submit(run, env, "PermissionRequest", **read)
        get_request(screen, 2)
        run(env, "PostToolUseFailure", **SHELL)
        assert command.result() is None
        (left,) = get_request(screen)
        assert left["tool"] == "Read" and not file.done()
        run(
            env,
            "PostToolBatch",
            tool_calls=[{"tool_name": "Read", "tool_input": {"file_path": "a.txt"}}],
        )
        assert file.result() is None
        assert card(screen)["state"] == "thinking"
        retry = pool.submit(run, env, "PermissionRequest", **read)
        get_request(screen)
        run(env, "SessionEnd")
        assert retry.result() is None
        assert not screen.device.interactions.display_entries()


def test_bridge_offline_or_unsupported_payload_never_decides(local):
    screen, env = local
    assert (
        run(
            env,
            "PermissionRequest",
            tool_name="Bash",
            tool_input={"command": "x", "run_in_background": True},
        )
        is None
    )
    assert run(env, "PermissionRequest", **SHELL, agent_id="worker") is None
    assert run({**env, "AGENT_DESK_SESSION": "off"}, "PermissionRequest", **SHELL) is None
    assert not screen.device.interactions.display_entries()
    offline = {**env, "CLAUDE_CONFIG_DIR": str(Path(env["CLAUDE_CONFIG_DIR"]) / "unconfigured")}
    assert run(offline, "PermissionRequest", **SHELL) is None
    assert not Path(offline["CLAUDE_CONFIG_DIR"]).exists()
