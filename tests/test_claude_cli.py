"""Optional real Claude Code test. All model responses are synthetic and served over loopback."""

import json
import os
import shutil
import subprocess
import threading
import uuid
from contextlib import suppress
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from conftest import action
from test_agents import CARD, task

from client import sessions

ROOT = Path(__file__).parents[1]
CLI = os.getenv("TEAM_HUB_CLAUDE_BIN")
pytestmark = pytest.mark.skipif(
    not CLI, reason="set TEAM_HUB_CLAUDE_BIN to an absolute Claude executable"
)


class Model(BaseHTTPRequestHandler):
    """Emit one preselected Team Hub call, then finish. Never store prompts or headers."""

    def log_message(self, *args):
        pass

    def do_POST(self):
        req = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        if "count_tokens" in self.path:
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"input_tokens":10}')
            return
        state = self.server
        # Read only the synthetic hook's structured result in these loopback tests.
        if getattr(state, "plugin", False):

            def scan(value):
                if isinstance(value, str) and "DESK_RESULT {" in value:
                    with suppress(ValueError):
                        state.desk_result = json.JSONDecoder().raw_decode(
                            value.rsplit("DESK_RESULT ", 1)[1]
                        )[0]
                elif isinstance(value, list):
                    for item in value:
                        scan(item)
                elif isinstance(value, dict):
                    for item in value.values():
                        scan(item)

            scan(req.get("messages", []))
            if dispatch := getattr(state, "dispatch", None):
                dispatch(req, state)
        for message in req.get("messages", []):
            if message.get("role") != "user" or not isinstance(message["content"], list):
                continue
            for part in message["content"]:
                if part.get("type") == "tool_result" and part.get("tool_use_id") == state.use_id:
                    state.result = part
        done = state.result is not None or not state.tool
        content = (
            {"type": "text", "text": ""}
            if done
            else {
                "type": "tool_use",
                "id": state.use_id,
                "name": state.tool
                if getattr(state, "plugin", False)
                else "mcp__agent-desk__" + state.tool,
                "input": {},
            }
        )
        self.send_response(200)
        self.send_header("Content-type", "text/event-stream")
        self.end_headers()

        def emit(kind, **data):
            msg = json.dumps({"type": kind, **data})
            self.wfile.write(f"event: {kind}\ndata: {msg}\n\n".encode())
            self.wfile.flush()

        emit(
            "message_start",
            message={
                "id": "msg_" + uuid.uuid4().hex,
                "type": "message",
                "role": "assistant",
                "content": [],
                "model": req.get("model", "test"),
                "stop_reason": None,
                "stop_sequence": None,
                "usage": {"input_tokens": 20, "output_tokens": 10},
            },
        )
        emit("content_block_start", index=0, content_block=content)
        emit(
            "content_block_delta",
            index=0,
            delta={"type": "text_delta", "text": "done"}
            if done
            else {"type": "input_json_delta", "partial_json": json.dumps(state.params)},
        )
        emit("content_block_stop", index=0)
        emit(
            "message_delta",
            delta={"stop_reason": "end_turn" if done else "tool_use", "stop_sequence": None},
            usage={"output_tokens": 5},
        )
        emit("message_stop")


@pytest.fixture
def fake_model():
    with ThreadingHTTPServer(("127.0.0.1", 0), Model) as fake:
        thread = threading.Thread(target=fake.serve_forever, daemon=True)
        thread.start()
        try:
            yield fake
        finally:
            fake.shutdown()
            thread.join(timeout=5)


def test_cli_create_isolate_resume(tmp_path, monkeypatch, lab, people, fake_model):
    _, sender, receiver = people
    assert Path(CLI).is_absolute() and Path(CLI).is_file()
    project = tmp_path / "private-project with spaces"
    project.mkdir()
    settings = tmp_path / "isolated-claude"
    settings.mkdir()
    home = tmp_path / "isolated-desk"
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(settings))
    monkeypatch.setenv("TEAM_HUB_HOME", str(home))
    sessions.install()
    token = lab.token(receiver)
    # Keep the token out of both the model environment and the MCP configuration.
    (home).mkdir()
    (home / "team-hub.json").write_text(json.dumps({"url": lab.url, "token": token}))
    uv = shutil.which("uv")
    assert uv
    config = tmp_path / "test-mcp.json"
    config.write_text(
        json.dumps(
            {
                "mcpServers": {
                    "agent-desk": {
                        "command": uv,
                        "args": [
                            "--offline",
                            "--directory",
                            str(ROOT),
                            "run",
                            "--no-sync",
                            "python",
                            "-m",
                            "client",
                            "serve",
                        ],
                    }
                }
            }
        )
    )
    env = {
        k: v
        for k, v in os.environ.items()
        if k.upper()
        in {
            "SYSTEMDRIVE",
            "PROGRAMDATA",
            "PROGRAMFILES",
            "PROGRAMFILES(X86)",
            "SYSTEMROOT",
            "PATH",
            "OS",
            "WINDIR",
            "PATHEXT",
            "COMSPEC",
            "USERPROFILE",
            "APPDATA",
            "LOCALAPPDATA",
            "TEMP",
            "TMP",
            "HOME",
            "LANG",
            "CLAUDE_CONFIG_DIR",
            "TEAM_HUB_HOME",
            "UV_CACHE_DIR",
        }
    }
    env.update(
        ANTHROPIC_BASE_URL=f"http://127.0.0.1:{fake_model.server_port}",
        ANTHROPIC_API_KEY="sk-ant-test-local-only",
        CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC="1",
        DISABLE_AUTOUPDATER="1",
        ENABLE_TOOL_SEARCH="false",
        NO_PROXY="127.0.0.1,localhost",
        PYTHONUTF8="1",
    )

    def call(tool, params, sid, resume=False):
        fake_model.tool = tool
        fake_model.params = params
        fake_model.use_id = "toolu_" + uuid.uuid4().hex
        fake_model.result = None
        cmd = [
            CLI,
            "-p",
            "Test " + tool,
            "--resume" if resume else "--session-id",
            sid,
            "--setting-sources",
            "user",
            "--mcp-config",
            str(config),
            "--strict-mcp-config",
            "--tools",
            "",
            "--allowedTools",
            "mcp__agent-desk__" + tool,
            "--max-turns",
            "3",
        ]
        r = subprocess.run(
            cmd, cwd=project, env=env, stdin=subprocess.DEVNULL, capture_output=True, timeout=60
        )
        assert r.returncode == 0, r.stderr[:450]
        result = fake_model.result
        assert result and not result.get("is_error"), str(result)[:400]
        assert all(s not in str(result) for s in [sid, project.name, token])
        return json.loads(result["content"][0]["text"])

    sid = str(uuid.uuid4())
    agent = call("create_agent", CARD, sid)["agent"]
    assert agent["here"] and agent["owner"] == receiver.me["id"]
    assert json.loads(sessions.locator(agent["agent_id"]).read_bytes())["session"] == sid
    draft = sender.post("letters", json=task(agent)).json()
    accepted = action(receiver, action(sender, draft, "publish"), "accept")
    assert call("team_inbox", {}, str(uuid.uuid4()))["total"] == 0
    pending = call("team_inbox", {}, sid, True)
    assert pending["items"][0]["id"] == accepted["id"]
    assert pending["items"][0]["agent_id"] == agent["agent_id"]
    received = call("team_read", {"letter_id": accepted["id"]}, sid, True)["letter"]
    assert received["mission"] == CARD["mission"] and received["picked_at"]
    assert sender.get("letters/" + accepted["id"]).json()["picked_at"] == received["picked_at"]
