"""User-scoped setup, local resume locators and a non-blocking mailbox observer."""

import asyncio
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from contextlib import asynccontextmanager, suppress
from dataclasses import replace
from pathlib import Path

from . import routing as local

REQUIRED = (
    "缺少本次 Claude Code 调用的会话凭证。请在 Hub 客户端目录运行 python -m client install-hooks，"
    "确认 MCP 名为 agent-desk，然后重新打开 Claude Code 主会话。请勿传入 Session ID。"
)


def hook_settings():
    # Use the CLI's exec form so repository paths are never interpreted by a shell.
    hook = {
        "type": "command",
        "command": sys.executable,
        "args": ["-I", "-S", str(Path(local.__file__).resolve())],
        "timeout": 3,
    }
    return {
        "PreToolUse": {"matcher": "^" + local.PREFIX, "hooks": [hook]},
        "UserPromptSubmit": {"hooks": [hook]},
        "SessionEnd": {"hooks": [hook]},
    }


def install(remove=False):
    folder = Path(os.getenv("CLAUDE_CONFIG_DIR") or Path.home() / ".claude")
    path = folder / "settings.json"
    if path.is_symlink():
        raise ValueError("请在真实用户设置文件中手动合并 hooks")
    original = path.read_bytes() if path.exists() else b""
    settings = json.loads(original.decode("utf-8-sig")) if original else {}
    if not isinstance(settings, dict) or not isinstance(settings.get("hooks", {}), dict):
        raise ValueError("无法合并设置，原文件保持不变")
    hooks = settings.setdefault("hooks", {})
    changed = False
    for event, entry in hook_settings().items():
        group = hooks.get(event, [])
        if not isinstance(group, list):
            raise ValueError("hooks 格式不正确，原文件保持不变")
        if remove and entry in group:
            group.remove(entry)
            if not group:
                del hooks[event]
            changed = True
        elif not remove and entry not in group:
            hooks.setdefault(event, []).append(entry)
            changed = True
    if not changed:
        return
    if original:
        local.private_write(folder / f"settings.team-hub-{time.time_ns()}.bak", original, once=True)
    if (path.read_bytes() if path.exists() else b"") != original:
        raise ValueError("设置文件已变化，请重新运行")
    local.private_write(path, (json.dumps(settings, ensure_ascii=False, indent=2) + "\n").encode())


def locator(agent_id):
    if not re.fullmatch("[a-f0-9]{32}", agent_id):
        raise ValueError("请粘贴完整的 Agent ID")
    return local.home() / "agents" / (agent_id + ".json")


def remember(agent_id, ticket):
    data = {k: ticket[k] for k in ("project", "session")}
    local.private_write(locator(agent_id), json.dumps(data).encode())


def resume(config, agent_id):
    """Only a human at this terminal can start an interactive session."""
    try:
        record = json.loads(locator(agent_id).read_bytes())
        route = local.local_session(record["session"], record["project"])
    except (OSError, ValueError, TypeError, KeyError, AttributeError):
        raise ValueError("未找到本机绑定，请回到创建该 Agent 的电脑和项目") from None
    client = replace(config, proof=local.proof(route["tag"], config.url))
    mine = client.request("GET", "agents", params={"mine": True})["agents"]
    if not any(a["agent_id"] == agent_id and a["here"] for a in mine):
        raise ValueError("当前账号或本地绑定与该 Agent 不匹配")
    exe = shutil.which("claude")
    if not exe:
        raise ValueError("没有找到 Claude Code CLI")
    print("即将恢复原会话。进入后可要求 Claude 调用 team_inbox。", flush=True)
    return subprocess.call([exe, "--resume", route["session"]], cwd=route["project"])


class Sessions:
    def __init__(self, config):
        self.config = config
        self.active = None
        self.current = None
        self.push = None
        self.changed = asyncio.Event()
        self.since = time.time()

    def connection(self, tag):
        return replace(self.config, proof=local.proof(tag, self.config.url))

    def scoped(self, mcp, tool, required=False):
        meta = mcp.get_context().request_context.meta
        use_id = meta.model_dump().get("claudecode/toolUseId") if meta else None
        ticket = local.consume(use_id, tool)
        if not ticket:
            if required:
                raise ValueError(REQUIRED)
            return self.config, None
        tag = ticket["tag"]
        if self.current != tag:
            self.activate(tag)
        return self.connection(tag), ticket

    def activate(self, tag, *, enroll=False):
        flag = local.home() / "watch" / tag
        stamp = hashlib.sha256(self.connection(tag).proof.encode()).digest()
        if enroll:
            local.private_write(flag, stamp)
        self.current = tag
        self.active = tag if flag.exists() and flag.read_bytes() == stamp else None
        self.since = time.time()
        self.changed.set()

    def still_current(self, tag):
        ended = local.home() / "ended" / tag
        return self.current == tag and (not ended.exists() or ended.stat().st_mtime < self.since)

    @asynccontextmanager
    async def lifespan(self, _):
        # The launch environment is only a hint for a content-free heartbeat.
        # Every tool call, including a read after /clear, requires its own ticket.
        if (local.home() / "device.key").exists():
            with suppress(OSError, KeyError, ValueError):
                ctx = local.local_session(
                    os.environ["CLAUDE_CODE_SESSION_ID"], os.environ["CLAUDE_PROJECT_DIR"]
                )
                self.activate(ctx["tag"])
        task = asyncio.create_task(self.watch())
        try:
            yield {}
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    async def watch(self):
        previous = None
        pushed = None
        while True:
            self.changed.clear()
            tag = self.active
            if not tag:
                await self.changed.wait()
                continue
            try:
                if not self.still_current(tag):
                    self.current = self.active = None
                    continue
                result = await asyncio.to_thread(
                    self.connection(tag).request, "POST", "agents/pulse"
                )
                if self.active == tag and self.still_current(tag):
                    stamp = result.get("stamp") if result["pending"] else None
                    batch = (tag, stamp)
                    notice = local.home() / "notices" / tag
                    if not stamp:
                        notice.unlink(missing_ok=True)
                    elif previous != batch or notice.exists():
                        local.private_write(notice, b"")
                    previous = batch
                    if stamp and self.push and pushed != batch:
                        await self.push()
                        pushed = batch
            except (ValueError, OSError, KeyError, TypeError):
                pass  # An offline hub must not trigger a second notice on reconnect.
            with suppress(TimeoutError):
                await asyncio.wait_for(self.changed.wait(), timeout=12)
