"""Build the same offline marketplace as the Hub without replacing a previous release."""

import hashlib
import json
import re
import tomllib
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from hub.app import app
from hub.marketplace import ARCHIVE_NAME, ROOT, archive


def release_version(data: bytes) -> str:
    project = tomllib.loads((ROOT / "pyproject.toml").read_text("utf8"))["project"]
    packages = tomllib.loads((ROOT / "uv.lock").read_text("utf8"))["package"]
    locked = next(p for p in packages if p["name"] == project["name"])
    with ZipFile(BytesIO(data)) as bundle:
        market = json.loads(bundle.read(".claude-plugin/marketplace.json"))
        if f"{market['name']}-marketplace.zip" != ARCHIVE_NAME:
            raise ValueError("市场名称和 Hub 下载文件名不匹配")
        # Follow the bundled marketplace, including across a plugin rename.
        (entry,) = market["plugins"]
        source = entry["source"]
        if source != f"./plugins/{entry['name']}":
            raise ValueError("市场清单中的插件名称和目录不匹配")
        manifest = source.removeprefix("./") + "/.claude-plugin/plugin.json"
        plugin = json.loads(bundle.read(manifest))
        if plugin["name"] != entry["name"]:
            raise ValueError("市场清单和插件清单中的名称不匹配")
    version = project["version"]
    versions = {
        "pyproject.toml": version,
        "uv.lock": locked["version"],
        "Hub": app.version,
        "plugin.json": plugin["version"],
        "marketplace.json": entry.get("version", plugin["version"]),
    }
    if not re.fullmatch(r"[0-9]+\.[0-9]+\.[0-9]+", version) or len(set(versions.values())) != 1:
        raise ValueError(f"请核对 Hub 和插件的发布版本 {versions}")
    return version


def verify_existing(path: Path, data: bytes) -> None:
    if path.read_bytes() != data:
        raise FileExistsError(f"{path} 已有不同内容，请递增版本后重新打包")


def package(directory: Path) -> Path:
    data = archive()
    folder = directory / release_version(data)
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / ARCHIVE_NAME
    checksum = f"{hashlib.sha256(data).hexdigest()}  {target.name}\n"
    files = {target: data, target.with_suffix(".zip.sha256"): checksum.encode("ascii")}
    # A prior build can survive a marketplace rename, or leave just its checksum.
    for path in folder.iterdir():
        if path.name.endswith(("-marketplace.zip", "-marketplace.zip.sha256")):
            if path not in files:
                raise FileExistsError(f"{path} 已占用此版本，市场更名后请递增版本")
            verify_existing(path, files[path])
    for path, content in files.items():
        try:
            with path.open("xb") as stream:
                stream.write(content)
        except FileExistsError:
            verify_existing(path, content)
    return target


if __name__ == "__main__":
    try:
        print(package(ROOT / "output/release"))
    except (ValueError, FileExistsError) as exc:
        raise SystemExit(str(exc)) from None
