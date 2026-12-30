// Short, synchronous, local transactions only. No lock may span an await.
// The route is stable across resume. An instance and its grants are not.
import fs from 'node:fs'
import path from 'node:path'
import { performance } from 'node:perf_hooks'
import { base, check, configPath, forget, hash, HubError, nonce, now, read, sign, write } from './local.mjs'

export const stale = '本次 TeamHub 授权已失效。请在原会话核对状态后重新操作。'
const locked = '本机协作状态正忙或不可用，已暂停此次操作。'
const stopped = 'TeamHub 协作已紧急停止。请本人核对进度后再恢复。'
const id = /^[a-f0-9]{32}$/
const directory = (ctx) => path.join(ctx.folder, 'runtime')
const file = (ctx) => path.join(directory(ctx), ctx.tag + '.json')
const endFile = (ctx) => path.join(directory(ctx), ctx.tag + '.end')
const flag = (ctx, all) => path.join(directory(ctx), all ? 'all.stop' : ctx.tag + '.stop')
export const scopeFolder = (config) => path.join(base, hash(config.url + '\0' + config.member))
export const lease = (ctx) => path.join(ctx.folder, 'listeners', ctx.tag + '.json')
export const controlFile = (ctx) => path.join(ctx.folder, 'control', ctx.tag + '.json')
export const promptKey = (e) => typeof e.prompt_id === 'string' && e.prompt_id ? hash(e.prompt_id) : null
export const routeName = (ctx) => hash('route:' + ctx.tag).slice(0, 12)
export const idleLimit = 1800
export const workLimit = 90

// A local marker can invalidate a permit but cannot authorize a request.
// The Hub also checks the pinned epoch in its mailbox transaction.
const modeFile = (folder) => path.join(folder, 'mode.json')
export function knownMode(config) {
  const marker = read(modeFile(scopeFolder(config)))
  return marker?.connection === config.connection ? marker : null
}
export function rememberMode(config, value) {
  check(value?.member === config.member && value.connection === config.connection &&
    typeof value.isolated === 'boolean' && Number.isSafeInteger(value.epoch) && value.epoch >= 0, stale)
  const target = modeFile(scopeFolder(config))
  const next = { connection: config.connection, epoch: value.epoch, isolated: value.isolated }
  const cached = knownMode(config)
  if (cached?.epoch === next.epoch && cached.isolated === next.isolated) return next
  return exclusive(target, () => {
    // Restoring a backup invalidates every connection and can roll back the
    // database clock. Compare epochs only within the current live pairing.
    check(read(configPath)?.connection === config.connection, stale)
    const previous = knownMode(config)
    check(!previous || previous.epoch <= next.epoch, stale)
    write(target, next)
    return next
  })
}

export function exclusive(target, fn, waitMs = 250) {
  const lock = target + '.lock'
  fs.mkdirSync(path.dirname(lock), { recursive: true, mode: 0o700 })
  const deadline = performance.now() + waitMs
  const wait = new Int32Array(new SharedArrayBuffer(4))
  for (;;) {
    try {
      fs.mkdirSync(lock, { mode: 0o700 })
      break
    } catch (error) {
      // Never steal another writer's lock based on a timer. Emergency stops
      // use a different file and can still supersede a stalled transaction.
      // Windows can report a pending directory removal as access denied.
      // Retrying mkdir never authorizes entry without owning the new lock.
      const contention = error.code === 'EEXIST' || (process.platform === 'win32' &&
        ['EACCES', 'EPERM', 'EBUSY'].includes(error.code))
      if (!contention || performance.now() >= deadline) throw new HubError(locked)
      Atomics.wait(wait, 0, 0, 5)
    }
  }
  try {
    const result = fn()
    check(!result?.then, locked)
    return result
  } finally {
    fs.rmdirSync(lock)
  }
}

export const transact = (ctx, fn) => exclusive(file(ctx), fn)

function marker(ctx, all, init) {
  const target = flag(ctx, all)
  if (init && !fs.existsSync(target)) {
    if (all && fs.existsSync(directory(ctx))) {
      // Never silently recreate a missing shared marker for existing routes.
      check(!fs.readdirSync(directory(ctx)).some((name) => /^[a-f0-9]{64}\.json$/.test(name)), locked)
    }
    try {
      write(target, { revision: nonce(16), stopped: false }, true)
    } catch (error) {
      if (error.code !== 'EEXIST') throw error
    }
  }
  const data = read(target)
  check(data && id.test(data.revision) && typeof data.stopped === 'boolean', locked)
  if (data.stopped) {
    // A resume acknowledges one exact stop. A concurrent or later stop
    // writes a different token, so it cannot be erased by a late resume.
    const resumed = read(target + '.resume')
    if (resumed?.of === data.revision && id.test(resumed.revision))
      return { ...data, stopped: false, revision: resumed.revision }
  }
  return data
}

// Never remove a stop marker to resume. Changing the revision invalidates
// in-flight work even when stop and resume happen between two checks.
export function safety(ctx, init = false) {
  const all = marker(ctx, true, init)
  const one = marker(ctx, false, init)
  const mode = read(modeFile(ctx.folder))
  const suffix = mode?.epoch || mode?.isolated ? ':' + mode.epoch + ':' + mode.isolated : ''
  return {
    // Invalidate all pre-v2 local permits, even on epoch zero. The stable
    // project/session proof and the emergency stop markers stay intact.
    revision: hash('teamhub-v2:' + all.revision + one.revision + suffix),
    stopped: all.stopped || one.stopped,
    stopScope: all.stopped ? 'all' : one.stopped ? 'route' : null,
    reason: all.reason || one.reason || null,
  }
}

export function setStopped(ctx, all, stop) {
  const target = flag(ctx, all)
  const revision = nonce(16)
  if (stop) {
    // The revocation point never waits for a lease, a transaction lock,
    // a scanner or a network response.
    write(target, { revision, stopped: true, at: now(), reason: '本人紧急停止' })
    const saved = read(target)
    check(saved?.stopped && saved.revision === revision, locked)
  } else {
    const previous = marker(ctx, all, false)
    if (!previous.stopped) return
    write(target + '.resume', { revision, of: previous.revision })
    check(marker(ctx, all, false).revision === revision, stale)
  }
}

export function runtime(ctx) {
  const state = read(file(ctx))
  if (!state) {
    check(!fs.existsSync(file(ctx)), locked)
    return null
  }
  check(id.test(state.instance) && typeof state.revision === 'string' &&
    Number.isSafeInteger(state.parent) && Number.isSafeInteger(state.seen), locked)
  if (read(endFile(ctx))?.instance === state.instance) state.ended = true
  return state
}

export function save(ctx, state) {
  write(file(ctx), state)
}

// Call under the route lock. A later ordinary prompt may clear "failed",
// but must never restore a listener or queued click from a failed job.
export function failWork(ctx, state) {
  state.failed = true
  state.job = null
  save(ctx, state)
  forget(controlFile(ctx))
}

function alive(pid) {
  if (pid <= 1) return false
  try {
    process.kill(pid, 0)
    return true
  } catch {
    return false
  }
}

export function current(ctx, config, ticket) {
  const state = runtime(ctx)
  const status = safety(ctx)
  check(!status.stopped, stopped)
  check(state && !state.ended && state.connection === config.connection &&
    state.revision === status.revision && read(configPath)?.connection === config.connection &&
    state.parent === process.ppid && (!ticket ||
      (ticket.instance === state.instance && ticket.revision === state.revision)), stale)
  return state
}

export function ticket(state) {
  return { instance: state.instance, revision: state.revision }
}

// Called by the synchronous SessionStart, or lazily on pairing within an
// already open session. The async listener can only join a live instance.
export function enter(ctx, config, { start = false, reclaim = false } = {}) {
  if (start) {
    // A compact/resume can reuse the same live parent. Revoke its reviewed
    // job even if another writer prevents registration of the new instance.
    const prior = runtime(ctx)
    if (prior?.isolated && !prior.ended && prior.parent === process.ppid)
      write(endFile(ctx), { instance: prior.instance })
  }
  return transact(ctx, () => {
    const old = runtime(ctx)
    const status = safety(ctx, !old)
    const bound = old && old.connection === config.connection && old.revision === status.revision
    const other = bound && !old.ended && old.parent !== process.ppid && alive(old.parent)
    if (other && !start && !reclaim) throw new HubError(stale)
    const expired = bound && (old.seen > now() || now() - old.seen >= idleLimit)
    if (start || !bound || old.ended || expired || old.parent !== process.ppid || (reclaim && old.ambiguous)) {
      const state = {
        connection: config.connection, instance: nonce(16), revision: status.revision,
        parent: process.ppid, seen: now(), ambiguous: !!other && !reclaim,
        priorTurn: bound ? old.turn || old.lastStop || old.priorTurn : undefined,
      }
      // The explicit re-enrollment command itself still owns the current
      // prompt. Transfer only its busy marker, never a grant or a job.
      if (reclaim && bound && old.ambiguous && old.parent === process.ppid &&
        old.busy && old.turn === old.busy) state.turn = state.busy = old.busy
      save(ctx, state)
      forget(lease(ctx))
      return state
    }
    // Expiry may be noticed first at the next Submit, without a matching
    // Stop. Retire the old permit before that input can clear the job.
    if (old.job && !running(old)) failWork(ctx, old)
    else if (old.failed) forget(controlFile(ctx))
    return old
  })
}

export function retire(ctx, config, event) {
  const state = runtime(ctx)
  if (!state || state.ended || state.parent !== process.ppid || state.connection !== config.connection) return
  const prompt = promptKey(event)
  // /clear emits its own prompt ID. A normal end is tied to the most recent turn.
  const expected = state.busy || state.turn || state.lastStop
  if (prompt && prompt === state.priorTurn && prompt !== expected) return
  if (event.reason !== 'clear' && prompt && expected && expected !== 'unknown' && expected !== prompt) return
  // End the captured instance even if a transaction is stalled. A late
  // callback can neither revive this instance nor tear down its successor.
  write(endFile(ctx), { instance: state.instance })
  return transact(ctx, () => {
    const latest = runtime(ctx)
    if (!latest || latest.instance !== state.instance) return
    latest.ended = true
    latest.failed = event.hook_event_name === 'StopFailure'
    latest.job = null
    latest.busy = null
    save(ctx, latest)
    const previous = read(lease(ctx))
    forget(lease(ctx))
    return previous
  })
}

export function running(state) {
  return !!state.job && state.job.until > now() && state.job.since <= now()
}

export function routes(config) {
  const folder = scopeFolder(config)
  const root = directory({ folder })
  if (!fs.existsSync(root)) return []
  return fs.readdirSync(root).filter((name) => /^[a-f0-9]{64}\.json$/.test(name)).map((name) => {
    const tag = name.slice(0, 64)
    return { tag, folder, proof: sign(Buffer.from(tag, 'hex'), config.url) }
  })
}
