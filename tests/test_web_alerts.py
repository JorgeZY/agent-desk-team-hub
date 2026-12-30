"""Run the browser notification adapter with an isolated permissions/DOM stub."""

import shutil
import subprocess

import pytest
from test_native_plugin import NODE, ROOT


@pytest.mark.skipif(not NODE, reason="Node.js required")
def test_web_preferences_delivery_and_account_switch(tmp_path):
    (tmp_path / "package.json").write_text('{"type":"module"}')
    for name in ("ui.js", "alerts.js", "mail.js"):
        shutil.copyfile(ROOT / "hub/web" / name, tmp_path / name)
    shutil.copyfile(ROOT / "plugins/hub/lib/scan.mjs", tmp_path / "scan.mjs")
    (tmp_path / "art.js").write_text("export const face=null, room=null, town=null")
    (tmp_path / "agents.js").write_text(
        "export const commandBox = s => s, findAgent = () => null, resumeLink = () => ''"
    )
    (tmp_path / "sprites.js").write_text("export const portraits=[]")
    script = r"""
import assert from 'node:assert/strict'
const store = new Map(), sent = [], requests = []
const alert = { innerHTML: '', replaceChildren() { this.innerHTML = '' } }
const modal = { open: false, addEventListener(){}, querySelector(){}, showModal(){} }
globalThis.setInterval = () => {}
globalThis.matchMedia = () => ({matches:true})
globalThis.document = {
  hidden: true, hasFocus: () => false, addEventListener(){}, querySelectorAll: () => [],
  querySelector: s => s === '#mail-alert' ? alert : s === '#modal' ? modal : null
}
globalThis.window = globalThis
window.isSecureContext = true
window.focus = () => {}
window.localStorage = { getItem: k => store.get(k), setItem: (k,v) => store.set(k,v) }
window.Notification = class {
  static permission = 'default'
  static async requestPermission(){ requests.push(true); this.permission = 'granted' }
  constructor(title, options) { sent.push(this); this.body = options.body; this.title = title }
  close(){ this.closed = true }
}
const {S, actions} = await import('./ui.js')
const {receiveAlerts, resetAlerts} = await import('./alerts.js')
S.me = {id:'a'}
let visits = 0
actions.mail = () => visits++
const notice = (cursor, self = 'a') => receiveAlerts({
    cursor, self, notices:{received:2, answered:1}, topic:'PRIVATE_TITLE', answer:'PRIVATE_REPLY'
})
function button(kind, checked) {
  return { dataset:{kind}, isConnected:true, getAttribute:()=>String(checked),setAttribute(){} }
}
notice('private-id.2')
assert.match(alert.innerHTML, /2 条新委派，1 个提问收到答复/)
assert.doesNotMatch(alert.innerHTML, /private-id|PRIVATE/)
assert.equal(requests.length + sent.length, 0)
await actions.toggleAlert(button('desktop', false))
assert.equal(requests.length, 1)
notice('next-id.2')
notice('next-id.2')
notice('foreign.2','b')
assert.equal(sent.length, 1)
assert.equal(sent[0].body, '2 条新委派，1 个提问收到答复')
sent[0].onclick()
assert.equal(visits, 1)
await actions.toggleAlert(button('page', true))
notice('again.2')
assert.equal(alert.innerHTML, '')
assert.equal(sent.length, 2)
assert.ok([...store.values()].every(s => !/private|PRIVATE|\.2/.test(s)))
resetAlerts()
assert.equal(sent[1].closed, true)
S.me = {id:'b'}
sent[1].onclick()
assert.equal(visits, 1)
notice('other.2','b')
assert.equal(sent.length, 2)
assert.match(alert.innerHTML, /新委派/)
Notification.permission = 'denied'
actions.alerts()
assert.match(modal.innerHTML, /通知已被阻止/)
assert.match(modal.innerHTML, /本机阅读终端/)
assert.match(modal.innerHTML, /\/hub:control on/)
assert.doesNotMatch(modal.innerHTML, /\/hub:control web/)
window.isSecureContext = false
actions.alerts()
assert.match(modal.innerHTML, /HTTPS/)
resetAlerts()

// A touch acceptance can win between rendering the button and clicking it.
// Reconcile by reading the new progress only, and never repeat the POST.
await import('./mail.js')
const calls = [], toasts = []
let state = 'accepted', refreshes = 0
S.sync = async () => { refreshes++ }
document.createElement = () => ({})
document.querySelector = s => s === '#toasts' ? {replaceChildren: el => toasts.push(el.textContent)} : null
globalThis.setTimeout = () => {}
globalThis.fetch = async (url, options) => {
  calls.push([options.method, url])
  if (options.method === 'POST') return {ok:false, status:409, json:async () => ({detail:'stale'})}
  return {ok:true, json:async () => ({recipient:'b', state})}
}
const item = {dataset:{id:'123', offer:'single', version:'2'}}
await actions.handoff(item)
assert.match(toasts.at(-1), /已经接单/)
state = 'replied'
await actions.handoff(item)
assert.match(toasts.at(-1), /已经答复/)
state = 'cancelled'
await assert.rejects(actions.handoff(item), /stale/)
assert.equal(refreshes, 3)
assert.equal(toasts.length, 2)
assert.deepEqual(calls, Array(3).fill([['POST','/api/v1/letters/123/start'],['GET','/api/v1/letters/123']]).flat())

// If the click committed but the response was lost, reconcile the status.
// With both requests down, give the user an explicit unknown result.
calls.length = 0
const record = {recipient:'b', sender:'a', by_plugin:true, state:'open', id:'123',
  version:2, agent_name:'Role', handoff:{offer:'next', queued_until:100}}
let offline = false
globalThis.fetch = async (url, options) => {
  calls.push(options.method)
  if (offline || options.method === 'POST') throw Error('lost')
  return {ok:true, json:async () => record}
}
await actions.handoff(item)
assert.match(toasts.at(-1), /已排队/)
offline = true
await assert.rejects(actions.handoff(item), /交办结果待核实/)
assert.deepEqual(calls, ['POST','GET','POST','GET'])
assert.equal(refreshes, 5)

// The recovery action follows the receipt, never infers a draft or work done.
offline = false
S.tab = 'mail'
const show = async () => {
  await actions.letter({...item, isConnected:true})
  return modal.innerHTML
}
assert.match(await show(), /已排队/)
record.handoff.reserved = true
assert.match(await show(), /已预留/)
delete record.handoff
record.state = 'accepted'
record.version++
assert.match(await show(), /等待原会话取件/)
assert.match(await show(), /\/hub:control start 123/)
record.picked_at = 50
assert.match(await show(), /\/hub:reply 123/)
assert.doesNotMatch(await show(), /已起草完成|\/hub:control start/)
S.me.isolated = true
assert.match(await show(), /独立审核终端/)
assert.doesNotMatch(await show(), /\/hub:reply|\/hub:control start/)
S.me = {id:'a'}
assert.match(await show(), /对方原会话已取件/)
assert.match(await show(), /\/hub:inbox 进度 123/)
"""
    subprocess.run([NODE, "--input-type=module", "-e", script], cwd=tmp_path, check=True, timeout=8)
