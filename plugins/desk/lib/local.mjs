// Files stay outside the versioned plugin cache. The v1 route format is shared
// with existing Agent Desk installations so upgrading doesn't strand roles.
import fs from 'node:fs'
import os from 'node:os'
import path from 'node:path'
import { createHash, createHmac, randomBytes } from 'node:crypto'

export const home = process.env.TEAM_HUB_HOME || path.join(os.homedir(), '.agent-desk')
export const base = path.join(home, 'plugin')
export const configPath = path.join(base, 'connection.json')
export const linkPath = path.join(home, 'desk-link.json')
export const pairPath = path.join(base, 'pairing.json')
export const now = () => Math.floor(Date.now() / 1000)
export class DeskError extends Error {}
export function check(ok, reason) {
  if (!ok) throw new DeskError(reason)
}
export const nonce = (n) => randomBytes(n).toString('hex')
export const hash = (value) => createHash('sha256').update(value).digest('hex')
export const sign = (key, text) => createHmac('sha256', key).update(text).digest('hex')

export function read(file) {
  try {
    return JSON.parse(fs.readFileSync(file, 'utf8'))
  } catch (e) {
    if (e.code === 'ENOENT') return null
    throw new DeskError('本机连接记录无法读取，请检查文件权限或重新配对。')
  }
}

export function write(file, data, once = false) {
  fs.mkdirSync(path.dirname(file), { recursive: true, mode: 0o700 })
  const tmp = file + '.' + nonce(12) + '.tmp'
  try {
    fs.writeFileSync(tmp, Buffer.isBuffer(data) ? data : JSON.stringify(data), { flag: 'wx', mode: 0o600 })
    if (once) fs.linkSync(tmp, file)
    else fs.renameSync(tmp, file)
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
  write(file, { tag: ctx.tag, notes: notes ?? (previous?.tag === ctx.tag ? previous.notes : '') })
}

export function notesFor(ctx, id) {
  if (typeof id !== 'string' || !/^[a-f0-9]{32}$/.test(id)) return ''
  const data = read(path.join(ctx.folder, 'roles', id + '.json'))
  return data?.tag === ctx.tag ? data.notes : ''
}

export function preview(ctx, config, plan, description) {
  const code = nonce(5)
  const expires = now() + 600
  const dest = path.join(ctx.queue, code + '.json')
  const entry = { plan, expires, connection: config.connection }
  write(dest, entry, true)
  // A single current reply per question. Never let an earlier confirmation
  // publish an edited draft, even if the remote letter version hasn't changed.
  if (plan.op === 'reply')
    write(replyPath(ctx, plan.id), { code, digest: hash(JSON.stringify(entry)) })
  return {
    local_preview: true,
    description,
    expires,
    confirm: '/desk:confirm ' + code,
    discard: '/desk:discard ' + code,
  }
}

function replyPath(ctx, id) {
  check(/^[0-9a-f]{32}$/.test(id), '问题编号无效。')
  return path.join(ctx.queue, 'latest', id + '.json')
}

function current(ctx, code, entry) {
  const ref = read(replyPath(ctx, entry.plan.id))
  return ref?.code === code && ref.digest === hash(JSON.stringify(entry))
}

export function latestReply(ctx, config, item) {
  const ref = read(replyPath(ctx, item.id))
  if (!ref || !/^[0-9a-f]{10}$/.test(ref.code)) return null
  const data = read(path.join(ctx.queue, ref.code + '.json'))
  if (
    !data || data.connection !== config.connection || data.expires <= now() ||
    data.plan?.op !== 'reply' || data.plan.id !== item.id ||
    data.plan.body?.version !== item.version || !current(ctx, ref.code, data)
  ) return null
  return { ...ref, ...data }
}

// If delivery was interrupted, keep the reviewed draft available under the
// same original deadline. Never replace a newer revision or retry a send.
export function restoreReply(ctx, config, draft) {
  const entry = { plan: draft.plan, expires: draft.expires, connection: config.connection }
  if (draft.expires > now() && current(ctx, draft.code, entry))
    write(path.join(ctx.queue, draft.code + '.json'), entry, true)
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

export function take(ctx, config, code) {
  const reason = '没有找到本会话的有效预览。请在原项目里重新预览。'
  check(/^[a-f0-9]{10}$/.test(code), reason)
  const file = path.join(ctx.queue, code + '.json')
  const tmp = file + '.' + nonce(6) + '.take'
  try {
    fs.renameSync(file, tmp)
  } catch {
    throw new DeskError(reason)
  }
  try {
    const data = read(tmp)
    check(data?.expires > now() && data.connection === config.connection, reason)
    if (data.plan.op === 'reply') check(current(ctx, code, data), '答复已更新，请确认最新预览。')
    return data.plan
  } finally {
    forget(tmp)
  }
}
