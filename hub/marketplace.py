"""A deterministic, code-only copy of the plugin marketplace for teammates without Git access."""

from functools import cache
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile, ZipInfo

ROOT = Path(__file__).resolve().parents[1]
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
    "reply",
    "run",
    "watch",
)
# Deliberate allowlist. Never archive a whole checkout, .git, server code, settings or data.
FILES = (
    ".claude-plugin/marketplace.json",
    "plugins/desk/.claude-plugin/plugin.json",
    "plugins/desk/README.md",
    "plugins/desk/bin/entry.mjs",
    "plugins/desk/bin/wake.mjs",
    "plugins/desk/bin/session.mjs",
    "plugins/desk/lib/session.mjs",
    "plugins/desk/lib/control.mjs",
    "plugins/desk/hooks/hooks.json",
    "plugins/desk/lib/link.mjs",
    "plugins/desk/lib/companions.mjs",
    "plugins/desk/lib/avatar.mjs",
    "plugins/desk/lib/looks.json",
    "plugins/desk/lib/looks.mjs",
    "plugins/desk/lib/local.mjs",
    "plugins/desk/lib/portrait.mjs",
    "plugins/desk/lib/work.mjs",
    "plugins/desk/lib/watch.mjs",
    *(f"plugins/desk/skills/{skill}/SKILL.md" for skill in SKILLS),
)


@cache
def archive():
    out = BytesIO()
    with ZipFile(out, "w") as bundle:
        for name in FILES:
            path = ROOT / name
            if path.resolve(strict=True) != path:
                raise ValueError("Market files must be regular files in the checkout")
            entry = ZipInfo(name)
            entry.create_system = 3
            entry.external_attr = 0o100644 << 16
            bundle.writestr(entry, path.read_bytes().replace(b"\r\n", b"\n"))
    return out.getvalue()
