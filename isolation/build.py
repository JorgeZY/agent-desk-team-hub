"""Compatibility command to extract the same unified hub installed from the marketplace."""

import argparse
from pathlib import Path

from hub.marketplace import FILES, ROOT, archive, validate_hooks
from hub.marketplace import PREFIX as PREFIX

BASE = ROOT / "plugins/hub"


def source(path):
    if path.resolve(strict=True) != path or not path.is_file():
        raise ValueError("构建只接受白名单内的普通文件")
    return path.read_text(encoding="utf8")


def bundle():
    """Tests stage only this snapshot, never credentials or unlisted files."""
    import json

    names = [n.removeprefix("plugins/hub/") for n in FILES if n.startswith("plugins/hub/")]
    files = {name: source(BASE / name) for name in names}
    validate_hooks(json.loads(files["hooks/hooks.json"])["hooks"])
    if any(source(BASE / name) != data for name, data in files.items()):
        raise ValueError("构建过程中源文件发生变化，请重新构建")
    return files


def build(target: Path):
    files = bundle()
    target.mkdir(parents=True, exist_ok=False)
    for name, content in files.items():
        dest = target / name
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(content, encoding="utf-8", newline="\n")
    return target


def marketplace() -> bytes:
    return archive()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("target", type=Path, help="新的本机插件目录，不覆盖已有文件")
    print(build(parser.parse_args().target).absolute())
