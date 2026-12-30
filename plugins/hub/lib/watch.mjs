// Watching is an explicit preference. A role, a browser badge, and a draft
// can advance an existing checkpoint but cannot opt the person into model turns.
import path from 'node:path'
import { check, nonce, now, read, write } from './local.mjs'
import { current, exclusive, safety, transact } from './runtime.mjs'

const file = (ctx) => path.join(ctx.folder, 'watch', ctx.tag + '.json')
const ledger = (ctx, config) => path.join(ctx.folder, 'watch', config.connection + '.budget')
const hourly = 3600
const routeMax = 3
const pairingMax = 10
// Unlike a route lock this ledger is shared across all active projects.
const ledgerWaitMs = 1000
function window(ctx, config, init = false) {
  const log = read(ledger(ctx, config))
  if (!log && init) return { time: now(), events: [] }
  check(Number.isSafeInteger(log?.time) && Array.isArray(log.events) && log.events.length <= pairingMax &&
    log.events.every((e) => Number.isSafeInteger(e?.at) && e.at <= log.time && /^[a-f0-9]{64}$/.test(e.route)),
  '本机提醒额度无法核对，已停止主动提醒。')
  // A wall clock rollback cannot release spent capacity.
  const time = Math.max(log.time, now())
  return { time, events: log.events.filter((e) => e.at > time - hourly) }
}

function available(ctx, log) {
  const route = routeMax - log.events.filter((e) => e.route === ctx.tag).length
  const pairing = pairingMax - log.events.length
  return { route: Math.max(0, route), pairing: Math.max(0, pairing) }
}

export function remaining(ctx, config) {
  return available(ctx, window(ctx, config, true))
}

// Called only while holding the originating route lock. A separate shared
// ledger serializes concurrent charges from different projects on this pairing.
export function debit(ctx, config, subscription) {
  const state = read(file(ctx))
  if (!allowed(ctx, state) || state.subscription !== subscription ||
    state.connection !== config.connection) return false
  const target = ledger(ctx, config)
  return exclusive(target, () => {
    if (!allowed(ctx, state)) return false // A stop may have arrived while waiting.
    const log = window(ctx, config)
    const { route, pairing } = available(ctx, log)
    if (!route || !pairing) return false
    log.events.push({ at: log.time, route: ctx.tag })
    write(target, log)
    return true
  }, ledgerWaitMs)
}

const checkpoint = /^(0|[a-f0-9]{32}\.[2-9])$/
const kinds = {
  received: '个新问题待确认',
  answered: '个提问收到答复',
  completed: '个答复已被对方标记完成',
  declined: '个提问被婉拒',
  withdrawn: '个收到的问题已撤回',
  closed: '个发出的问题已关闭',
  incoming_expired: '个收到的问题已过期',
  outgoing_expired: '个发出的问题已过期',
}
const session = '仅当前项目的这个 Claude Code 主会话'
function allowed(ctx, state) {
  if (state?.enabled !== true || !state.subscription) return false
  const status = safety(ctx)
  return !status.stopped && state.revision === status.revision
}
export function watching(ctx, config) {
  try {
    const state = read(file(ctx))
    return allowed(ctx, state) && !state.idle && state.connection === config.connection
  } catch {
    return false
  }
}

export function settings(ctx, config, arg) {
  check(['', 'status', 'on', 'off'].includes(arg), '请输入 /hub:watch on、off 或 status。')
  return transact(ctx, () => {
    const target = file(ctx)
    if (arg === 'off') write(target, { enabled: false })
    if (arg === 'on' && !watching(ctx, config)) {
      const live = current(ctx, config)
      const budget = ledger(ctx, config)
      exclusive(budget, () => write(budget, window(ctx, config, true)), ledgerWaitMs)
      write(target, {
        enabled: true, revision: live.revision, connection: config.connection, subscription: nonce(16),
      })
    }
    const state = read(target)
    const enabled = allowed(ctx, state) && state.connection === config.connection
    return {
      enabled, registered: enabled && !state.idle,
      last_sync: state?.synced ?? null, scope: session,
      remaining: enabled ? remaining(ctx, config) : { route: 0, pairing: 0 },
      next: !enabled ? '主动提醒默认关闭。可手动查收，或输入 /hub:watch on 开启。'
        : '主动提醒会使用模型回合。每小时本路由最多 3 次，同一配对共 10 次，输入 /hub:watch off 静音。',
    }
  })
}

export function follow(ctx, config, result, ticket) {
  if (!['create', 'update', 'delegate', 'accept', 'reply'].includes(result.committed) &&
    !result.roles?.some((role) => role.here && role.plugin_ready && !role.paused) &&
    !result.items?.length && !result.letter?.by_plugin && !result.by_plugin) return
  return transact(ctx, () => {
    current(ctx, config, ticket)
    const target = file(ctx)
    const previous = read(target)
    if (!allowed(ctx, previous) || previous.connection !== config.connection) return false
    if (previous.idle || (!previous.cursor && result.committed === 'delegate')) {
      const state = { ...previous, idle: false }
      if (!state.cursor && result.committed === 'delegate' && /^[a-f0-9]{32}$/.test(result.letter?.id))
        state.cursor = result.letter.id + '.2'
      write(target, state)
    }
    return true
  })
}

function message(data) {
  check(
    typeof data.cursor === 'string' &&
      checkpoint.test(data.cursor) &&
      typeof data.active === 'boolean' &&
      data.notices &&
      typeof data.notices === 'object' &&
      !Array.isArray(data.notices),
    '无效的进度回执',
  )
  const counts = []
  for (const [kind, n] of Object.entries(data.notices)) {
    check(Object.hasOwn(kinds, kind) && Number.isSafeInteger(n) && n > 0 && n <= 1000000, '无效的提醒')
    counts.push(n + ' ' + kinds[kind])
  }
  return counts.join('，')
}

// Run at most one request in the background. A slow Hub cannot delay a device
// tap. Only the current idle owner may consume a response at a safe point.
export function observer(ctx, config, api, listener) {
  const control = listener.web || listener.device
  const target = file(ctx)
  let pending
  let running = false
  let finished = !watching(ctx, config)
  const subscription = !finished && read(target).subscription
  let next = 0
  let backoff = 6
  let waitingForTap = false

  async function poll(state) {
    running = true
    try {
      const data = await api('plugin/watch', { cursor: state.cursor ?? null }, 'POST', 2800)
      const text = message(data)
      // Give a human click the first opportunity to handle a new arrival. Keep
      // serving controls and re-query before notifying: a tap, cancellation
      // or busy handoff may have overtaken this response.
      if (control && data.notices.received && !waitingForTap) {
        waitingForTap = true
        next = now() + 10
        return
      }
      waitingForTap = false
      pending = {
        state: { ...state, cursor: data.cursor, idle: !data.active },
        base: state.cursor,
        text: data.cursor !== state.cursor ? text : '',
        at: now(),
      }
      next = now() + 12
      backoff = 6
    } catch (error) {
      if ([401, 403, 404, 409, 426].includes(error.status)) finished = true
      next = now() + (error.status === 429 ? 60 : backoff)
      backoff = Math.min(60, backoff * 2)
    } finally {
      running = false
    }
  }

  return {
    get finished() {
      return finished
    },
    tick() {
      try {
        return transact(ctx, () => listener.active() && checkProgress())
      } catch {
        // Without a reliable local checkpoint a notice could loop indefinitely.
        finished = true
      }
    },
  }

  function checkProgress() {
    if (finished || running || (!pending && now() < next)) return
    const state = read(target)
    if (!allowed(ctx, state) || state.subscription !== subscription) {
      finished = true
      return
    }
    if (pending) {
      const result = pending
      pending = undefined
      if (result.at >= now() - 5 && result.base === state.cursor) {
        finished = !!result.state.idle
        // Throttle disk writes and keep the last successful sync observable.
        const changed = result.state.cursor !== state.cursor
        if (result.text || finished || changed || !state.synced || now() - state.synced >= 60) {
          write(target, {
            ...result.state,
            synced: now(),
            notified: result.text ? now() : state.notified,
          })
        }
        return result.text ? { message: result.text, subscription } : undefined
      }
    }
    // Stop can run immediately after a notice. Coalesce bursts even across
    // those generations and never start a rapid sequence of model turns.
    if (state.notified <= now() && now() < state.notified + 12) {
      next = state.notified + 12
      return
    }
    void poll(state)
  }
}
