"""Fault injection at the local commit point, using the native plugin and no network."""

import pytest
from test_native_plugin import NODE
from test_runtime_budget import node

pytestmark = pytest.mark.skipif(not NODE, reason="Node.js required")


def test_review_recovery_preserves_exact_draft_and_never_restores_a_superseded_one(tmp_path):
    node(
        tmp_path,
        """
import { awaitingReply, latestReply, preview, restoreReply, take } from './local.mjs'
ctx.queue = ctx.folder+'/drafts/'+ctx.tag
const state = { ...config, revision: '2'.repeat(64) }
const item = { id:'3'.repeat(32), version:3 }
function propose(answer) {
  const plan = { op:'reply', id:item.id, body:{version:item.version,answer} }
  preview(ctx,config,plan,{},state)
  return latestReply(ctx,config,item,state.revision)
}
const first = propose('first')
assert.ok(awaitingReply(ctx,state))
take(ctx,config,first.code,state.revision)
assert.ok(!awaitingReply(ctx,state))
restoreReply(ctx,first)
assert.deepEqual(latestReply(ctx,config,item,state.revision),first)
const restored = take(ctx,config,first.code,state.revision)
assert.equal(restored.plan.body.answer,'first')
const next = propose('next')
restoreReply(ctx,first)
assert.throws(() => take(ctx,config,first.code,state.revision))
assert.deepEqual(latestReply(ctx,config,item,state.revision),next)
assert.ok(awaitingReply(ctx,state))
""",
    )


def test_mode_cache_ignores_a_superseded_pairing_after_restore(tmp_path):
    node(
        tmp_path,
        """
import { knownMode, rememberMode } from './runtime.mjs'
const first = { ...config, member:'a'.repeat(32), url:'http://127.0.0.1' }
const latest = { ...first, connection:'b'.repeat(32) }
const incoming = (key, epoch) => ({ ...key, epoch, isolated:epoch % 2 === 1 })
write(configPath, first)
rememberMode(first, incoming(first, 9))
assert.throws(() => rememberMode(first, incoming(first, 8)))
write(configPath, latest)
assert.equal(knownMode(latest), null)
rememberMode(latest, incoming(latest, 2))
assert.throws(() => rememberMode(first, incoming(first, 11)))
assert.equal(knownMode(latest).epoch, 2)
assert.equal(knownMode(latest).isolated, false)
""",
    )


def test_atomic_replace_preserves_the_old_record_on_failure(tmp_path):
    node(
        tmp_path,
        """
import fs from 'node:fs'
write(configPath, config)
const rename = fs.renameSync
const before = fs.readdirSync(ctx.folder)
const after = {connection:'b'.repeat(32)}
const win = process.platform === 'win32'
let count = 0, first
let errors = ['EPERM']
fs.renameSync = (src, dst) => {
  assert.equal(dst, configPath)
  first ??= src
  assert.equal(src, first)
  assert.deepEqual(JSON.parse(fs.readFileSync(dst, 'utf8')), config)
  assert.deepEqual(JSON.parse(fs.readFileSync(src, 'utf8')), after)
  count++
  if (errors.length) throw Object.assign(new Error('mock'), {code:errors.shift()})
  return rename(src, dst)
}
for (const code of ['EIO', 'EPERM']) {
  first = undefined
  count = 0
  errors = Array(20).fill(code)
  assert.throws(() => write(configPath, after), {code})
  assert.equal(count, win && code === 'EPERM' ? 8 : 1)
  assert.deepEqual(read(configPath), config)
  assert.deepEqual(fs.readdirSync(ctx.folder), before)
}
count = 0
first = undefined
errors = win ? ['EPERM', 'EACCES', 'EBUSY'] : []
write(configPath, after)
assert.equal(count, win ? 4 : 1)
assert.deepEqual(read(configPath), after)
assert.throws(() => write(configPath, config, true), {code:'EEXIST'})
// An abandoned writer hint cannot suspend a reader or act as an authorization.
const hint = configPath + '.replacing'
fs.mkdirSync(hint)
fs.utimesSync(hint, new Date(0), new Date(0))
const wait = Atomics.wait
Atomics.wait = () => { throw new Error('stale replacement marker') }
assert.deepEqual(read(configPath), after)
Atomics.wait = wait
fs.rmdirSync(hint)
assert.deepEqual(read(configPath), after)
assert.deepEqual(fs.readdirSync(ctx.folder), before)
""",
    )


@pytest.mark.parametrize("blocked", ["lease", "runtime"])
def test_busy_listener_cannot_start_when_stop_cannot_commit(tmp_path, blocked):
    node(
        tmp_path,
        """
import fs from 'node:fs'
import path from 'node:path'
import { arm } from './control.mjs'
import { submitted } from './turn.mjs'
import { lease, promptKey, runtime } from './runtime.mjs'
process.env.CLAUDE_CODE_ENTRYPOINT = 'cli'
write(configPath, config)
enter(ctx, config)
const previous = arm(ctx, config, {hook_event_name:'SessionStart'}, true)
const event = {session_id:'synthetic', prompt_id:'one', prompt:'ordinary work'}
submitted(event, ctx, config)
assert.ok(previous.active() && previous.busy())
const stop = {...event, hook_event_name:'Stop'}
const blocked = SWITCH_FILE
const file = blocked === 'lease' ? lease(ctx) : path.join(ctx.folder, 'runtime', ctx.tag+'.json')
const rename = fs.renameSync
fs.renameSync = (src, dst) => {
  if (dst === file) throw Object.assign(new Error('mock'), {code:'EIO'})
  return rename(src, dst)
}
assert.throws(() => arm(ctx, config, stop, true), {code:'EIO'})
assert.equal(runtime(ctx).busy, promptKey(event))
assert.equal(previous.active(), blocked === 'lease')
assert.ok(!previous.active() || previous.busy())
fs.renameSync = rename
const next = arm(ctx, config, stop, true)
assert.ok(!previous.active() && next.active() && !next.busy())
assert.equal(arm(ctx, config, stop, true), null)
""".replace("SWITCH_FILE", repr(blocked)),
    )
