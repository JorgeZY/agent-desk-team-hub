"""Exercise the actual settings module with a small, offline DOM and fake Hub."""

import shutil
import subprocess

import pytest
from test_native_plugin import NODE, ROOT


@pytest.mark.skipif(not NODE, reason="Node.js required")
def test_personal_and_admin_panels_recheck_the_displayed_choice(tmp_path):
    (tmp_path / "package.json").write_text('{"type":"module"}')
    for name in ("ui.js", "security.js"):
        shutil.copyfile(ROOT / "hub/web" / name, tmp_path / name)
    (tmp_path / "art.js").write_text("export const face=null, room=null, town=null")
    (tmp_path / "sprites.js").write_text("export const portraits=[]")
    script = r"""
import assert from 'node:assert/strict'
let panel, expired = 0, syncs = 0
const writes = [], notices = []
const modal = {
  open: true, addEventListener(){}, querySelector(){}, append: el => notices.push(el.textContent)
}
globalThis.setInterval = globalThis.setTimeout = () => {}
globalThis.matchMedia = () => ({matches:true})
globalThis.document = {
  addEventListener(){}, querySelectorAll: () => [], createElement: () => ({setAttribute(){}}),
  querySelector: s => s === '#modal' ? modal : s.includes('.mode-panel') ? panel : null
}
const {S, actions} = await import('./ui.js')
const {refreshSecurity} = await import('./security.js')
const team = {forced:false, revision:3}
const me = {member:'a', revision:2, epoch:0, team_revision:3, mode:'ordinary', mixed:true,
  name:'<test> & "me"', handle:'local', preference:'ordinary', pending:2}
S.me = {id:'a', admin:false}
S.expired = () => expired++
S.sync = async () => syncs++
globalThis.fetch = async (url, opts) => {
  const path = url.replace('/api/v1/security/', '')
  if (opts.method === 'PUT') {
    writes.push([path, JSON.parse(opts.body)])
    return Response.json({})
  }
  if (path === 'mode') return Response.json(me)
  if (path === 'policies') return Response.json({team, members:[me]})
  throw Error('unexpected request')
}
function button(action, nth=0) {
  const html = modal.innerHTML.split('data-action="' + action + '"')[nth+1]?.split('>')[0]
  assert.ok(html, action)
  return { isConnected:true, dataset:Object.fromEntries([...html.matchAll(/data-(\w+)="([^"]*)"/g)]
    .map(([,k,v])=>[k,v])) }
}
await actions.security()
assert.match(modal.innerHTML, /切换到隔离模式/)
assert.doesNotMatch(modal.innerHTML, /modePolicy|打开审核授权/)
const original = button('chooseMode')
await actions.chooseMode(original)
assert.match(modal.innerHTML, /<strong>2<\/strong> 封/)
assert.equal(writes.length, 0)
await actions.saveMode(button('saveMode'))
assert.deepEqual(writes.shift(), ['mode',{member:'a', mode:'isolated',revision:2,team_revision:3}])
Object.assign(me, {revision:3,epoch:1,mode:'isolated',member_forced:true,forced:true})
await actions.chooseMode(original)
assert.match(notices.at(-1), /重新核对/)
assert.match(modal.innerHTML, /个人强制策略/)
assert.doesNotMatch(modal.innerHTML, /chooseMode/)
panel = {isConnected:true, dataset:{version:'3/3/1'}, classList:{contains:()=>true}}
modal.scrollTop = 17
Object.assign(me, {team_revision:4,team_forced:true})
Object.assign(team, {revision:4,forced:true})
await refreshSecurity()
assert.match(modal.innerHTML, /全员策略、个人强制策略/)
assert.equal(modal.scrollTop,17)
panel = null
S.me.admin = true
await actions.modePolicy()
assert.doesNotMatch(modal.innerHTML, /<test>/)
assert.match(modal.innerHTML, /&lt;test&gt; &amp; &quot;me&quot;/)
actions.confirmPolicy(button('confirmPolicy',1))
assert.equal(writes.length,0)
await actions.saveMode(button('saveMode'))
assert.deepEqual(writes.shift(), ['policies/a',{forced:false,revision:3,team_revision:4}])
actions.confirmPolicy(button('confirmPolicy'))
assert.match(modal.innerHTML, /包括管理员和新成员/)
await actions.saveMode(button('saveMode'))
assert.deepEqual(writes.shift(), ['policies',{forced:false,revision:4}])
assert.equal(syncs,3)
S.me.id = 'b'
await actions.security()
assert.equal(expired,1)
assert.equal(writes.length,0)
"""
    subprocess.run([NODE, "--input-type=module", "-e", script], cwd=tmp_path, check=True, timeout=8)
