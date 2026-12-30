// Files stay outside the versioned plugin cache. The v1 route format is shared
// with existing Agent Desk installations so upgrading doesn't strand roles.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { createHash, createHmac, randomBytes } from 'node:crypto'

// Respect an explicitly selected legacy reviewer directory on upgrade.
// The operating mode itself always comes from this connection's Hub.
export const home = process.env.TEAM_HUB_ISOLATED_HOME || process.env.TEAM_HUB_HOME ||
  path.join(os.homedir(), '.agent-desk')
if (!path.isAbsolute(home)) throw new Error('TeamHub 需要绝对路径。')
export const base = path.join(home, 'plugin')
export const configPath = path.join(base, 'connection.json')
export const linkPath = path.join(home, 'desk-link.json')
export const pairPath = path.join(base, 'pairing.json')
export const now = () => Math.floor(Date.now() / 1000)
export class HubError extends Error {}
export function check(ok, reason) {
  if (!ok) throw new HubError(reason)
}
export const nonce = (n) => randomBytes(n).toString('hex')
export const hash = (value) => createHash('sha256').update(value).digest('hex')
export const sign = (key, text) => createHmac('sha256', key).update(text).digest('hex')

// Windows can deny a rename while another process has the destination open.
// The hint only gives a pending replace a brief gap between local readers.
// It is never a lock or evidence of permission, even if a writer crashes.
const pause = new Int32Array(new SharedArrayBuffer(4))
const hint = (file) => file + '.replacing'
const retryDelays = [2, 4, 8, 12, 16, 24, 32]

function yieldToWriter(file) {
  if (process.platform !== 'win32' || !fs.existsSync(hint(file))) return
  // A reader should not reopen the file halfway through a writer's backoff.
  // A leftover hint after a crash must not slow down the route indefinitely.
  let changed
  try { changed = fs.statSync(hint(file)).mtimeMs } catch { return }
  const until = performance.now() + Math.min(130, changed + 200 - Date.now())
  while (performance.now() < until && fs.existsSync(hint(file))) Atomics.wait(pause, 0, 0, 4)
}

function replace(tmp, file) {
  let created = false
  try {
    for (let retry = 0; ; retry++) {
      try {
        return fs.renameSync(tmp, file)
      } catch (e) {
        if (process.platform !== 'win32' || retry >= retryDelays.length ||
          !['EPERM', 'EACCES', 'EBUSY'].includes(e.code)) throw e
        if (!retry) {
          try {
            fs.mkdirSync(hint(file), { mode: 0o700 })
            created = true
          } catch {}
        }
        // Retry only the same complete temporary file. Never unlink the
        // previous state, rerun the transaction or replay any network request.
        Atomics.wait(pause, 0, 0, retryDelays[retry])
      }
    }
  } finally {
    if (created) try { fs.rmdirSync(hint(file)) } catch {}
  }
}

export function read(file) {
  yieldToWriter(file)
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'))
  } catch (e) {
    if (e.code === 'ENOENT') return null
    throw new HubError('本机连接记录无法读取，请检查文件权限或重新配对。')
  }
}

export function write(file, data, once = false) {
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 })
  const tmp = file + '.' + nonce(12) + '.tmp'
  try {
    fs.writeFileSync(tmp, Buffer.isBuffer(data) ? data : JSON.stringify(data), { flag: 'wx', mode: 0o600 })
    if (once) fs.linkSync(tmp, file)
    else replace(tmp, file)
  } finally {
    fs.rmSync(tmp, { force: true })
  }
}
export function forget(file) {
  fs.rmSync(file, { force: true })
}

function deviceKey() {
  const file = path.join(home, 'routing', 'device.key')
  if (!fs.existsSync(file)) {
    try {
      write(file, randomBytes(32), true)
    } catch (e) {
      if (e.code !== 'EEXIST') throw e
    }
  }
  const k = fs.readFileSync(file)
  check(k.length === 32, '本机绑定密钥无效，保留原文件并从备份还原。')
  return k
}

export function principal(event, config) {
  check(
    !event.agent_id &&
      typeof event.session_id === 'string' &&
      /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i.test(event.session_id),
    '请在 Claude Code 主会话内执行。',
  )
  const root = process.env.CLAUDE_PROJECT_DIR || event.cwd
  check(typeof root === 'string' && path.isAbsolute(root), '无法定位本次会话的项目。')
  const project = fs.realpathSync.native(root)
  const normalized = process.platform === 'win32' ? project.replaceAll('/', '\\').toLowerCase() : project
  const session = event.session_id.toLowerCase()
  const tag = sign(deviceKey(), 'v1\0' + normalized + '\0' + session)
  const proof = sign(Buffer.from(tag, 'hex'), config.url)
  const folder = path.join(base, hash(config.url + '\0' + config.member))
  return { session, project, tag, proof, folder, queue: path.join(folder, 'drafts', tag) }
}

export function remember(ctx, card, notes) {
  const id = card.agent_id
  check(/^[a-f0-9]{32}$/.test(id) && card.here === true, '名片不属于本会话。')
  const locator = { project: ctx.project, session: ctx.session }
  write(path.join(home, 'routing', 'agents', id + '.json'), locator)
  const file = path.join(ctx.folder, 'roles', id + '.json')
  const previous = read(file)
  const consistent = previous?.tag === ctx.tag && Number.isSafeInteger(previous.version) &&
    [previous.version, previous.version + 1].includes(card.version) && typeof previous.notes === 'string' &&
    previous.revision === hash(JSON.stringify([previous.version, previous.notes]))
  const text = notes ?? (consistent ? previous.notes : '')
  write(file, { tag: ctx.tag, notes: text, version: card.version, paused: card.paused,
    revision: hash(JSON.stringify([card.version, text])) })
}

export function notesFor(ctx, id, version) {
  if (!/^[0-9a-f]{32}$/.test(id) || !Number.isSafeInteger(version)) return ''
  const data = read(path.join(ctx.folder, 'roles', id + '.json'))
  if (data?.tag !== ctx.tag || data.version !== version || data.paused !== false ||
      typeof data.notes !== 'string' ||
      data.revision !== hash(JSON.stringify([version, data.notes]))) return ''
  return data.notes
}

function latest(ctx, id) {
  check(/^[0-9a-f]{32}$/.test(id), '预览编号无效。')
  return path.join(ctx.queue, 'latest', id + '.json')
}

function current(ctx, code, entry) {
  if (!entry?.edit || !Number.isSafeInteger(entry.number)) return false
  const ref = read(latest(ctx, entry.edit))
  return ref?.code === code && ref.digest === hash(JSON.stringify(entry))
}

// The latest pointers are the commit record, one per question. Reading them
// also recovers a successfully staged preview after a crash. Consuming one
// preview must not release a different question or an updated revision.
export function awaitingReply(ctx, state) {
  const folder = path.join(ctx.queue, 'latest')
  if (!fs.existsSync(folder)) return false
  for (const name of fs.readdirSync(folder)) {
    if (!/^[a-f0-9]{32}\.json$/.test(name)) continue
    const ref = read(path.join(folder, name))
    if (ref?.reply !== true) continue
    check(/^[0-9a-f]{10}$/.test(ref.code), '无法核对待审稿，请重新预览。')
    const entry = read(path.join(ctx.queue, ref.code + '.json'))
    if (!entry || entry.expires <= now() || entry.revision !== state.revision ||
        entry.connection !== state.connection || entry.route !== ctx.tag) continue
    check(entry.plan?.op === 'reply' && entry.plan.id + '.json' === name &&
      current(ctx, ref.code, entry), '无法核对待审稿，请重新预览。')
    return true
  }
  return false
}

const reason = '没有找到本会话的有效预览。请核对最新草稿并在原项目里重新预览。'
function inspect(ctx, config, code, revision) {
  check(/^[0-9a-f]{10}$/.test(code), reason)
  const data = read(path.join(ctx.queue, code + '.json'))
  check(data && revision && data.route === ctx.tag && data.revision === revision && data.connection === config.connection &&
    data.created <= now() && data.expires > now() && current(ctx, code, data), reason)
  return data
}

// A new question starts a new edit. Only the person can select an existing
// question for revision. The model never chooses the editing identity.
export function editQuestion(ctx, config, code, revision) {
  const data = inspect(ctx, config, code, revision)
  check(data.plan.op === 'delegate', reason)
  return { edit: data.edit, number: data.number, target: data.plan.body.agent_id }
}

// Called while holding the route lock. The latest pointer is the commit
// point. An orphan file or a preview from an older installation cannot send.
export function preview(ctx, config, plan, description, grant) {
  const code = nonce(5)
  const created = now()
  const expires = created + 600
  const { revision } = grant
  let edit = plan.op === 'reply' ? plan.id : nonce(16)
  if (grant.edit) {
    const ref = read(latest(ctx, grant.edit))
    check(ref?.number === grant.number, reason)
    const previous = inspect(ctx, config, ref.code, revision)
    check(previous.plan.op === 'delegate' && plan.op === 'delegate' &&
      previous.plan.body.agent_id === plan.body.agent_id, reason)
    edit = previous.edit
  }
  const number = (read(latest(ctx, edit))?.number ?? 0) + 1
  const entry = {
    plan, created, expires, connection: config.connection, revision, edit, number,
    route: ctx.tag, source: grant.owner ? 'handoff' : 'command',
  }
  write(path.join(ctx.queue, code + '.json'), entry, true)
  write(latest(ctx, edit), { code, number, reply: plan.op === 'reply', digest: hash(JSON.stringify(entry)) })
  return {
    local_preview: true, description, expires, revision: number,
    confirm: '/hub:confirm ' + code,
    discard: '/hub:discard ' + code,
  }
}

export function latestReply(ctx, config, item, revision) {
  const ref = read(latest(ctx, item.id))
  if (!ref || !/^[0-9a-f]{10}$/.test(ref.code)) return null
  const data = read(path.join(ctx.queue, ref.code + '.json'))
  if (
    !data || data.route !== ctx.tag || !revision || data.revision !== revision || data.connection !== config.connection ||
    data.created > now() || data.expires <= now() || data.plan?.op !== 'reply' ||
    data.plan.id !== item.id || data.plan.body?.version !== item.version || !current(ctx, ref.code, data)
  ) return null
  // Do not merge index-only fields into the hashed draft. A definite 429
  // allows restoring these exact bytes for a fresh human review.
  return { ...data, code: ref.code, digest: ref.digest }
}

// A known rejection may be shown for a fresh manual device review. An
// ambiguous delivery or a superseded revision must never be retried.
export function restoreReply(ctx, draft) {
  const { code, digest, ...entry } = draft
  if (entry.expires > now() && current(ctx, code, entry))
    write(path.join(ctx.queue, code + '.json'), entry, true)
}

export function take(ctx, config, code, revision) {
  const entry = inspect(ctx, config, code, revision)
  const file = path.join(ctx.queue, code + '.json')
  const tmp = file + '.' + nonce(6) + '.take'
  try {
    fs.renameSync(file, tmp)
  } catch {
    throw new HubError(reason)
  }
  try {
    const actual = read(tmp)
    check(current(ctx, code, actual) && actual.revision === revision &&
      JSON.stringify(actual) === JSON.stringify(entry), reason)
    return entry
  } finally {
    forget(tmp)
  }
}

export function stillApproved(ctx, code, entry) {
  check(entry.created <= now() && entry.expires > now() && current(ctx, code, entry), reason)
}

export function prune(ctx) {
  if (!fs.existsSync(ctx.queue)) return
  const latest = path.join(ctx.queue, 'latest')
  if (fs.existsSync(latest)) {
    for (const name of fs.readdirSync(latest)) {
      if (!/^[a-f0-9]{32}\.json$/.test(name)) continue
      const file = path.join(latest, name)
      try {
        if (fs.statSync(file).mtimeMs < Date.now() - 600000) forget(file)
      } catch {}
    }
  }
  for (const name of fs.readdirSync(ctx.queue)) {
    if (!/^[a-f0-9]{10}\.json(\.[a-f0-9]+\.take)?$/.test(name)) continue
    const file = path.join(ctx.queue, name)
    try {
      if (fs.statSync(file).mtimeMs < Date.now() - 600000) forget(file)
    } catch {}
  }
}
