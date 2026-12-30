"""Real marketplace and Claude Code, no personal settings, model or physical USB."""

import json
import subprocess
import time
import uuid
from concurrent.futures import ThreadPoolExecutor
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from zipfile import ZipFile

import pytest
from desk_screen import screen_bridge
from test_claude_cli import CLI, fake_model  # noqa: F401
from test_interactive_desk import profile
from test_session_hooks import INTERACTIVE, REPO

from hub.marketplace import archive

pytestmark = pytest.mark.skipif(
    not CLI or not REPO, reason="set TEAM_HUB_CLAUDE_BIN and TEAM_HUB_DESK_REPO"
)


def test_real_cli_install_migrate_and_touch(tmp_path, monkeypatch, fake_model):  # noqa: F811
    project = tmp_path / "unpaired project"
    project.mkdir()
    desk = SimpleNamespace(home=tmp_path / "no hub")
    env = profile(tmp_path, desk)
    env["ANTHROPIC_BASE_URL"] = f"http://127.0.0.1:{fake_model.server_port}"
    settings = Path(env["CLAUDE_CONFIG_DIR"])
    monkeypatch.setenv("CLAUDE_CONFIG_DIR", str(settings))
    market = tmp_path / "private marketplace"
    with ZipFile(BytesIO(archive())) as package:
        package.extractall(market)

    def cli(*args):
        out = subprocess.run(
            [CLI, *args],
            env=env,
            cwd=project,
            capture_output=True,
            stdin=subprocess.DEVNULL,
            timeout=50,
        )
        assert out.returncode == 0, (out.stderr + out.stdout)[:350]
        return out.stdout

    cli("plugin", "marketplace", "add", str(market))
    cli("plugin", "install", "hub@agent-team-hub", "--scope", "user")
    path = settings / "settings.json"
    old = json.loads(path.read_bytes())
    custom = {"type": "command", "command": "node", "args": ["-e", "process.exit(0)"]}
    handler = {
        "type": "command",
        "command": str(project / "AgentDeskHook.exe"),
        "args": ["hook", "--agent", "claude", "--port", "47824"],
        "async": True,
        "timeout": 2,
    }
    old["hooks"] = {"SessionStart": [{"hooks": [custom, handler]}]}
    path.write_text(json.dumps(old), encoding="utf8")
    with screen_bridge(REPO, desk, [env]) as screen:
        screen.server.check_migration()
        assert screen.server.plugin_ready
        assert json.loads(path.read_bytes())["hooks"] == {"SessionStart": [{"hooks": [custom]}]}
        assert (
            json.loads((settings / "settings.json.agent-desk-pre-plugin.bak").read_bytes()) == old
        )
        fake_model.plugin = True
        dst = project / "temporary.txt"
        for tool, params, action in [
            ("Write", {"file_path": str(dst), "content": "touch test"}, "deny"),
            ("Write", {"file_path": str(dst), "content": "touch test"}, "allow"),
        ]:
            fake_model.use_id = "toolu_" + uuid.uuid4().hex
            fake_model.result = None
            fake_model.tool = tool
            fake_model.params = params
            sent = set()
            screen.tick(report=INTERACTIVE)
            with ThreadPoolExecutor(1) as pool:
                proc = pool.submit(
                    cli,
                    "-p",
                    "Run the isolated test",
                    "--session-id",
                    str(uuid.uuid4()),
                    "--setting-sources",
                    "user",
                    "--strict-mcp-config",
                    "--permission-mode",
                    "default",
                    "--tools",
                    tool,
                    "--max-turns",
                    "3",
                )
                while not proc.done():
                    screen.tick(report=INTERACTIVE)
                    for row in screen.frame.get("interactions", []):
                        key = row["id"]
                        if key not in sent:
                            sent.add(key)
                            assert row["project"] == project.name
                            assert row["tool"] == "Write" and str(dst) in row["detail"]
                            screen.tick(f"interaction {key} {action}\n", report=INTERACTIVE)
                    time.sleep(0.05)
                proc.result()
            assert len(sent) == 1, (tool, action, fake_model.result, screen.store.diagnostics())
            if action == "deny":
                assert not dst.exists()
            else:
                assert dst.read_text(encoding="utf8") == "touch test"
            assert not screen.device.interactions.display_entries()
            assert "touch test" not in json.dumps(screen.store.snapshot())
    assert not desk.home.exists()
