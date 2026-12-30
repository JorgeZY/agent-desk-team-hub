"""A deterministic, code-only copy of the plugin marketplace for teammates without Git access."""

import json
from functools import cache
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
ARCHIVE_NAME = "agent-team-hub-marketplace.zip"
SKILLS = (
    "agent",
    "avatar",
    "confirm",
    "connect",
    "control",
    "delegate",
    "device",
    "discard",
    "disconnect",
    "find",
    "inbox",
    "knowledge",
    "reply",
    "run",
    "watch",
)
# Deliberate allowlist. Never archive a whole checkout, .git, server code, settings or data.
FILES = (
    ".claude-plugin/marketplace.json",
    "plugins/hub/.claude-plugin/plugin.json",
    "plugins/hub/README.md",
    "plugins/hub/bin/entry.mjs",
    "plugins/hub/bin/isolated.mjs",
    "plugins/hub/bin/channel.mjs",
    "plugins/hub/bin/broker.mjs",
    "plugins/hub/bin/review.mjs",
    "plugins/hub/bin/policy.mjs",
    "plugins/hub/bin/openrouter.mjs",
    "plugins/hub/bin/worker.mjs",
    "plugins/hub/bin/view.mjs",
    "plugins/hub/bin/safety.mjs",
    "plugins/hub/bin/start.mjs",
    "plugins/hub/bin/guard.mjs",
    "plugins/hub/bin/wake.mjs",
    "plugins/hub/bin/session.mjs",
    "plugins/hub/lib/session.mjs",
    "plugins/hub/lib/reader.mjs",
    "plugins/hub/lib/runtime.mjs",
    "plugins/hub/lib/intent.mjs",
    "plugins/hub/lib/delivery.mjs",
    "plugins/hub/lib/control.mjs",
    "plugins/hub/hooks/hooks.json",
    "plugins/hub/lib/link.mjs",
    "plugins/hub/lib/companions.mjs",
    "plugins/hub/lib/avatar.mjs",
    "plugins/hub/lib/looks.json",
    "plugins/hub/lib/looks.mjs",
    "plugins/hub/lib/local.mjs",
    "plugins/hub/lib/portrait.mjs",
    "plugins/hub/lib/work.mjs",
    "plugins/hub/lib/turn.mjs",
    "plugins/hub/lib/privacy.mjs",
    "plugins/hub/lib/scan.mjs",
    "plugins/hub/lib/sensitive.json",
    "plugins/hub/lib/watch.mjs",
    *(f"plugins/hub/skills/{skill}/SKILL.md" for skill in SKILLS),
)


PREFIX = "${CLAUDE_PLUGIN_ROOT}/"


def validate_hooks(hooks):
    required = {
        "SessionStart": ("start", None, None),
        "SessionEnd": ("session", None, None),
        "StopFailure": ("session", None, None),
        "UserPromptSubmit": ("entry", None, None),
        "UserPromptExpansion": ("entry", "^hub:", "block"),
        "PreToolUse": ("guard", None, "block"),
        "PostToolUse": ("entry", "^Skill$", None),
    }
    for event, groups in hooks.items():
        allowed = [[PREFIX + "bin/session.mjs"]]
        if event in required:
            allowed.append([PREFIX + f"bin/{required[event][0]}.mjs"])
        if event in ("SessionStart", "Stop"):
            allowed.append([PREFIX + "bin/wake.mjs"])
        for group in groups:
            for hook in group["hooks"]:
                wake = hook.get("args") == [PREFIX + "bin/wake.mjs"]
                if (
                    hook.get("type") != "command"
                    or hook.get("command") != "node"
                    or bool(hook.get("asyncRewake")) != wake
                    or hook.get("args") not in allowed
                ):
                    raise ValueError("插件的 Hook 已改变，请先复核兼容性")
    for event, (script, matcher, failure) in required.items():
        matches = [
            (group, hook)
            for group in hooks.get(event, [])
            for hook in group["hooks"]
            if hook.get("args") == [PREFIX + f"bin/{script}.mjs"]
        ]
        if len(matches) != 1:
            raise ValueError(f"{event} 必须包含唯一的 {script}.mjs")
        group, hook = matches[0]
        if (
            group.get("matcher") != matcher
            or hook.get("async")
            or hook.get("onFailure") != failure
            or hook.get("if")
            or hook.get("once")
        ):
            raise ValueError(f"{event} 的同步执行条件或失败处理已改变")


@cache
def archive():
    def checked(name):
        path = ROOT / name
        if path.resolve(strict=True) != path:
            raise ValueError("Market files must be regular files in the checkout")
        return path.read_bytes().replace(b"\r\n", b"\n")

    snapshot = {name: checked(name) for name in FILES}
    validate_hooks(json.loads(snapshot["plugins/hub/hooks/hooks.json"])["hooks"])
    if any(checked(name) != data for name, data in snapshot.items()):
        raise ValueError("构建过程中源文件发生变化，请重新构建")
    return package(snapshot)


def package(files: dict[str, bytes]) -> bytes:
    out = BytesIO()
    with ZipFile(out, "w") as bundle:
        for name, data in files.items():
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            bundle.writestr(entry, data)
    return out.getvalue()
