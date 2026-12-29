"""Exercise the public art modules and the exact archive used by Claude Code."""

import json
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from hub.avatar import LOOKS, pocket, validate_avatar

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "hub" / "web"
NODE = shutil.which("node")


def test_brand_and_public_gallery(lab):
    browser = lab.client()
    page = browser.get(lab.url + "/").raise_for_status()
    assert "<title>TeamHub</title>" in page.text
    assert "desk.svg" not in page.text
    ui = browser.get(lab.url + "/assets/ui.js").raise_for_status().text
    assert "<b>TeamHub</b>" in ui
    asset = browser.get(lab.url + "/assets/companions.js").raise_for_status()
    assert "javascript" in asset.headers["Content-Type"]
    assert asset.content == (ROOT / "plugins/desk/lib/companions.mjs").read_bytes()
    for name in ("avatar.mjs", "looks.mjs"):
        asset = browser.get(lab.url + "/assets/" + name).raise_for_status()
        assert "javascript" in asset.headers["Content-Type"]
        assert "node:fs" not in asset.text
        if name == "looks.mjs":
            assert json.loads(asset.text.removeprefix("export default ")) == LOOKS
        else:
            assert asset.content == (ROOT / "plugins/desk/lib/avatar.mjs").read_bytes()
    for name in ("work.mjs", "local.mjs", "looks.json"):
        assert browser.get(lab.url + "/assets/" + name).status_code == 404


@pytest.fixture
def web_art(tmp_path):
    if not NODE:
        pytest.skip("Node.js 20+ required for pixel-art tests")
    # Serve the same modules as /assets without a canvas or a running browser.
    (tmp_path / "package.json").write_text('{"type":"module"}')
    for name in [
        "portraits.js",
        "sprites.js",
        "characters.js",
        "art.js",
        "looks.js",
        "avatar-file.js",
    ]:
        shutil.copyfile(WEB / name, tmp_path / name)
    lib = ROOT / "plugins" / "desk" / "lib"
    for name in ["looks.json", "looks.mjs", "avatar.mjs"]:
        shutil.copyfile(lib / name, tmp_path / name)
    shutil.copyfile(lib / "companions.mjs", tmp_path / "companions.js")
    return lib


def test_art_and_generated_roles(tmp_path, web_art):
    lib = web_art
    source = r"""
import assert from 'node:assert/strict'
import {companions,styleOf} from './companions.js'
import {gallery,portraitPixels} from './portraits.js'
import {portraits,presets,sprite} from './sprites.js'
const {randomPortrait}=await import(process.argv[2])
const keys=portraits.map(p=>sprite(p.avatar))
assert.equal(new Set(keys).size,12)
assert.equal(new Set(gallery.map(id=>styleOf(id).kind)).size,8)
for(const key of [...keys,...companions.keys()]){
  assert.match(key,/^[a-f0-9]{256}$/)
  const grid=portraitPixels(key)
  assert.equal(grid.length,1024)
  assert(grid.every(p=>p===null||/^[a-f0-9]{6}$/.test(p)))
  assert(grid.filter(Boolean).length>200)
  assert.notDeepEqual(grid,portraitPixels(key,true))
}
for(const {avatar} of portraits){
  assert.deepEqual( (portraitPixels(avatar)), portraitPixels(sprite(avatar)))
}
const taken=new Set()
while(taken.size<32){
  const next=randomPortrait(taken)
  assert(!taken.has(next))
  taken.add(next)
  if(taken.size<=8)assert.equal(new Set([...taken].map(id=>styleOf(id).kind)).size,taken.size)
}
// A real v0.4 compact portrait should be recognised. A hand-edited one must
// go through the unmodified pixel renderer even when it differs by a single dot.
const old='0000000000000000000001111110000000011999999110000019aaaaaaaa9100019aaaaaaaaaa91019a7877777777a911a971177771179a11aa7117777117aa11abf77444477fba101ba77777777ab10001baaaaaaaab1000001111111111000001aaaa44aaaa1000141aa1441aa14100111bb1111bb11100001110000111000'
for(const id of [old,...keys,...gallery]){
  assert(portraitPixels(id))
  assert.equal(portraitPixels('a'+id.slice(1)),null)
}
console.log(JSON.stringify(Object.fromEntries(presets.map(k=>[k,sprite(k)]))))
"""
    entry = tmp_path / "test.mjs"
    entry.write_text(source, encoding="utf-8")
    result = subprocess.run(
        [NODE, entry, (lib / "portrait.mjs").as_uri()], text=True, capture_output=True, timeout=30
    )
    assert result.returncode == 0, result.stderr
    animals = json.loads(result.stdout)
    assert len(animals) == 6
    if desk := os.environ.get("TEAM_HUB_DESK_REPO"):
        import runpy

        bridge = runpy.run_path(str(Path(desk) / "bridge" / "desk_personal.py"))
        assert animals == {name: bridge["sprite"](name) for name in animals}


def test_detailed_art_roundtrips_and_pocket_agreement(tmp_path, web_art):
    shutil.copyfile(ROOT / "tests/portraits.mjs", tmp_path / "test.mjs")
    result = subprocess.run(
        [NODE, "test.mjs", (web_art / "portrait.mjs").as_uri()],
        cwd=tmp_path,
        capture_output=True,
        timeout=30,
    )
    assert result.returncode == 0, result.stderr.decode("utf-8", errors="replace")
    images = json.loads(result.stdout)
    assert len(images) > 80
    for key, thumbnail in images.items():
        assert validate_avatar(key) == key
        assert pocket(key) == thumbnail
        assert len(thumbnail) == 256 and thumbnail.strip("0")
        assert set(thumbnail) <= set("0123456789abcdef")
