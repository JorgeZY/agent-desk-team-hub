// Local only. Each excerpt is an approved snapshot for one exact recipient,
// route, connection and frozen role. No indexing of checkout files or history.
import fs from 'node:fs'
import path from 'node:path'
import { check, hash, nonce, now, read, write } from '../lib/local.mjs'
import { privateTerms, publicData } from '../lib/privacy.mjs'
import { stale, transact } from '../lib/runtime.mjs'
import { id } from './channel.mjs'

export const digest = (value) => hash(JSON.stringify(value))
export const empty = digest([])
const day = 86400
const file = (ctx) => path.join(ctx.folder, 'isolated-facts', ctx.tag + '.json')
const allowed = /^[a-f0-9]{64}$/
const rules = new URL('../lib/sensitive.json', import.meta.url)
const baseline = hash(fs.readFileSync(rules))

// A reviewer can run for hours. Do not keep making decisions with a cached
// rule module after a partial upgrade or a private-term change during review.
export function policy() {
  check(hash(fs.readFileSync(rules)) === baseline, stale)
  return privateTerms()
}
export const version = (n) => Number.isSafeInteger(n) && n > 0 && n <= 2147483647
export function text(s, length, multi = false, optional = false) {
  check(typeof s === 'string' && [...s].length <= length && (optional || s.trim()) &&
    !/[\p{Cs}\p{Cf}\u0000-\u0008\u000b-\u001f\u007f-\u009f\u2028\u2029]/u.test(s) &&
    (multi || !/[\n\t]/.test(s)), '文字内容或长度不合要求。')
  return s.trim()
}

// Check each value as well as direct copies split across fields. "prompt"
// uses the same user-defined literals, private role notes and offline rules.
export function scan(ctx, values) {
  policy()
  check(Array.isArray(values) && values.every((s) => typeof s === 'string'), stale)
  // A key adjacent to another word must not rely on a token-boundary regex.
  check(!/sk-or-v1-[a-f0-9]{64}/iu.test(values.join('').normalize('NFKC').replace(/\s+/gu, '')), stale)
  publicData(ctx, { prompt: [...values, values.join('')] })
}

export function fields(ctx, op, obj) {
  let body
  if (op === 'reply') {
    body = { answer: text(obj.answer, 4000, true), source: text(obj.source, 300, true, true) }
  } else if (op === 'delegate') {
    body = { topic: text(obj.topic, 60), question: text(obj.question, 2000, true) }
  } else {
    check(['create', 'update'].includes(op) && Array.isArray(obj.skills) &&
      obj.skills.length > 0 && obj.skills.length <= 8, stale)
    body = {
      name: text(obj.name, 20), mission: text(obj.mission, 240),
      project: text(obj.project, 32, false, true), skills: obj.skills.map((v) => text(v, 16)),
    }
    check(!/[\\/:]/.test(body.project), stale)
  }
  scan(ctx, Object.values(body).flat())
  return publicData(ctx, body)
}

function scope(job, role, peer) {
  check(id(role.agent_id) && version(role.version) && id(peer) &&
    peer !== job.config.member && role.owner === job.config.member &&
    role.here === true && role.plugin_ready === true && role.paused === false, stale)
  return digest([job.ctx.tag, job.config.connection, role.agent_id, role.version, peer])
}

function stored(ctx) {
  const data = read(file(ctx))
  if (!data) return []
  check(Array.isArray(data) && data.length <= 128, stale)
  const ids = new Set()
  for (const { checksum, ...v } of data) {
    check(id(v.id) && !ids.has(v.id) && allowed.test(v.scope) && digest(v) === checksum &&
      Number.isSafeInteger(v.created) && Number.isSafeInteger(v.expires) &&
      v.created < v.expires && v.expires <= v.created + 30 * day &&
      v.label === text(v.label, 46) && v.text === text(v.text, 600, true), stale)
    ids.add(v.id)
  }
  return data.filter((v) => v.expires > now() && v.created <= now())
}

export function add(job, role, peer, label, excerpt, days) {
  const created = now()
  check(Number.isSafeInteger(days) && days >= 1 && days <= 30, stale)
  const v = {
    id: nonce(16), scope: scope(job, role, peer), created, expires: created + days * day,
    peer, agent: role.agent_id, version: role.version,
    label: text(label, 46), text: text(excerpt, 600, true),
  }
  scan(job.ctx, [v.label, v.text])
  return transact(job.ctx, () => {
    job.live()
    const data = stored(job.ctx)
    check(data.length < 128, '本机资料已满，请先撤销旧资料。')
    write(file(job.ctx), [...data, { ...v, checksum: digest(v) }])
    return v.id
  })
}

export function revoke(job, key) {
  transact(job.ctx, () => {
    job.live()
    const data = stored(job.ctx)
    check(id(key) && data.some((v) => v.id === key), stale)
    write(file(job.ctx), data.filter((v) => v.id !== key))
  })
}

export function list(job, role, peer) {
  const key = role && scope(job, role, peer)
  return stored(job.ctx).filter((v) => !key || v.scope === key)
}

export function snapshot(job, role, peer, selected) {
  check(selected.length <= 6 && selected.every(id) &&
    new Set(selected).size === selected.length, stale)
  const data = list(job, role, peer)
  const entries = selected.map((key) => {
    const v = data.find((e) => e.id === key)
    check(v, stale)
    return v
  })
  scan(job.ctx, entries.flatMap((v) => [v.label, v.text]))
  return {
    hash: digest(entries), entries,
    facts: entries.map((v, i) => ({ id: 'F' + (i + 1), text: v.text })),
  }
}

export function modelInput(ctx, kind, item, role, facts = []) {
  check(['delegate', 'reply'].includes(kind) && facts.length <= 6, stale)
  const input = {
    topic: text(item.topic, 60), question: text(item.question, 2000, true),
    role: text(role.name, 20), mission: text(role.mission, 240),
  }
  if (kind === 'reply') {
    input.facts = facts.map((v, i) => {
      check(v.id === 'F' + (i + 1), stale)
      return { id: v.id, text: text(v.text, 600, true) }
    })
  } else check(!facts.length, stale)
  scan(ctx, [input.topic, input.question, input.role, input.mission, ...facts.map((v) => v.text)])
  return input
}

export function candidate(ctx, kind, value, entries = []) {
  check(value && Object.getPrototypeOf(value) === Object.prototype &&
    Object.keys(value).length === 2, stale)
  if (kind === 'delegate') return fields(ctx, kind, value)
  const refs = value.source_ids
  check(kind === 'reply' && Array.isArray(refs) && refs.length <= entries.length &&
    new Set(refs).size === refs.length, stale)
  const source = refs.map((ref) => {
    check(typeof ref === 'string' && /^F[1-6]$/.test(ref), stale)
    return text(entries[Number(ref[1]) - 1]?.label, 46)
  }).join('、')
  return fields(ctx, kind, { answer: value.answer, source })
}
