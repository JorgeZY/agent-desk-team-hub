"""Keep the Hub and the artifact installed by Claude Code on one release."""

import hashlib
import json
from io import BytesIO
from zipfile import ZipFile

import pytest

from hub.app import app
from hub.marketplace import ARCHIVE_NAME, archive
from scripts.package_marketplace import package, release_version


def test_package_matches_hub_and_is_repeatable(tmp_path):
    path = package(tmp_path)
    assert path == tmp_path / app.version / "agent-team-hub-marketplace.zip"
    assert path.read_bytes() == archive()
    assert path.with_suffix(".zip.sha256").read_text("ascii") == (
        f"{hashlib.sha256(archive()).hexdigest()}  {path.name}\n"
    )
    assert package(tmp_path) == path


def test_version_mismatch_stops_before_writing(tmp_path, monkeypatch):
    monkeypatch.setattr(app, "version", "different")
    with pytest.raises(ValueError, match="发布版本"):
        package(tmp_path)
    assert not list(tmp_path.iterdir())


def manifest_zip(name, *, plugin_name=None, override=None, market="agent-team-hub"):
    entry = {"name": name, "source": f"./plugins/{name}"}
    if override:
        entry["version"] = override
    plugin = {"name": plugin_name or name, "version": app.version}
    data = BytesIO()
    with ZipFile(data, "w") as bundle:
        metadata = {"name": market, "plugins": [entry]}
        bundle.writestr(".claude-plugin/marketplace.json", json.dumps(metadata))
        bundle.writestr(f"plugins/{name}/.claude-plugin/plugin.json", json.dumps(plugin))
    return data.getvalue()


def test_marketplace_rename_checks_both_manifests():
    for name in ("desk", "hub"):
        assert release_version(manifest_zip(name)) == app.version
    with pytest.raises(ValueError, match="名称不匹配"):
        release_version(manifest_zip("hub", plugin_name="desk"))
    with pytest.raises(ValueError, match="下载文件名"):
        release_version(manifest_zip("hub", market="obsolete"))
    with pytest.raises(ValueError, match="发布版本"):
        release_version(manifest_zip("hub", override="different"))


def test_different_zip_cannot_replace_existing_release(tmp_path):
    folder = tmp_path / app.version
    folder.mkdir()
    original = folder / ARCHIVE_NAME
    original.write_bytes(b"previous release")
    with pytest.raises(FileExistsError, match="递增版本"):
        package(tmp_path)
    assert original.read_bytes() == b"previous release"
    assert not original.with_suffix(".zip.sha256").exists()


def test_existing_checksum_protects_missing_zip(tmp_path):
    folder = tmp_path / app.version
    folder.mkdir()
    checksum = folder / (ARCHIVE_NAME + ".sha256")
    checksum.write_bytes(b"previous checksum")
    with pytest.raises(FileExistsError, match="递增版本"):
        package(tmp_path)
    assert checksum.read_bytes() == b"previous checksum"
    assert not checksum.with_suffix("").exists()


def test_renaming_marketplace_cannot_reuse_a_release(tmp_path):
    folder = tmp_path / app.version
    folder.mkdir()
    prior = folder / "old-marketplace.zip"
    prior.write_bytes(b"older marketplace")
    with pytest.raises(FileExistsError, match="市场更名"):
        package(tmp_path)
    assert list(folder.iterdir()) == [prior]
