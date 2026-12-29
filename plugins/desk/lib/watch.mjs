// One local checkpoint per Hub, member, real project and main session. A phone,
// Bridge or browser isn't needed. No prompt, title, name or answer is stored.
import path from 'node:path'
import { check, now, read, write } from './local.mjs'

const file = (ctx) => path.join(ctx.folder, 'watch', ctx.tag + '.json')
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
const enabled = (state) => !!state && state.enabled !== false && !state.idle
export function watching(ctx) {
  try {
    return enabled(read(file(ctx)))
  } catch {
    // A damaged checkpoint must not disable a separately authorized Desk.
    return false
  }
}

export function settings(ctx, arg) {
  check(['', 'status', 'on', 'off'].includes(arg), '请输入 /desk:watch on、off 或 status。')
  const target = file(ctx)
  if (arg === 'off') write(target, { enabled: false })
  if (arg === 'on' && !watching(ctx)) write(target, { enabled: true })
  const state = read(target)
  return {
    enabled: state?.enabled !== false,
    registered: enabled(state),
    legacy: !!state?.legacy,
    last_sync: state?.synced ?? null,
    scope: session,
    next:
      state?.enabled === false
        ? '已静音。输入 /desk:watch on 恢复。仍可手动查收。'
        : state?.legacy
          ? '旧版 Hub 只支持待办提醒，完整进度需要升级 Hub 至 0.9。'
          : enabled(state)
            ? '保持交互式会话打开。新问题、答复和结束状态会触发简短提醒，每次唤醒会用一个模型回合。输入 /desk:watch off 静音。'
            : '有角色或发出委派后自动跟踪。输入 /desk:watch off 可提前静音。',
  }
}

// Never subscribe on the strength of a model's proposed draft. A successful
// publish, an existing bound role or a real envelope establishes participation.
export function follow(ctx, result) {
  if (
    !['create', 'update', 'delegate', 'accept', 'reply'].includes(result.committed) &&
    !result.roles?.some((role) => role.here && role.plugin_ready && !role.paused) &&
    !result.items?.length &&
    !result.letter?.by_plugin &&
    !result.by_plugin
  )
    return
  const target = file(ctx)
  const previous = read(target)
  if (previous?.enabled === false) return false
  if (!enabled(previous) || (!previous.cursor && result.committed === 'delegate')) {
    const state = { ...previous, enabled: true, idle: false }
    // Establish a lower bound even if the other party replies or declines
    // before the sender finishes this turn and Stop runs for the first time.
    if (!state.cursor && result.committed === 'delegate' && /^[a-f0-9]{32}$/.test(result.letter?.id))
      state.cursor = result.letter.id + '.2'
    write(target, state)
  }
  return true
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
export function observer(ctx, api, device) {
  const target = file(ctx)
  let pending
  let running = false
  let finished = !watching(ctx)
  let next = 0
  let backoff = 6
  let waitingForTap = false

  async function poll(state) {
    running = true
    try {
      const data = await api('plugin/watch', { cursor: state.cursor ?? null }, 'POST', 2800)
      const text = message(data)
      // Give the device the first opportunity to handle a new arrival. Keep
      // serving its tickets and re-query before notifying: a tap, cancellation
      // or busy handoff may have overtaken this response.
      if (device && data.notices.received && !waitingForTap) {
        waitingForTap = true
        next = now() + 10
        return
      }
      waitingForTap = false
      pending = {
        state: { enabled: true, cursor: data.cursor, idle: !data.active },
        base: state.cursor,
        text: data.cursor !== state.cursor ? text : '',
        at: now(),
      }
      next = now() + 12
      backoff = 6
    } catch (error) {
      if ([401, 403].includes(error.status)) finished = true
      if (error.status === 404) {
        // 0.7 knows only a pending stamp. Do not treat errors as deliveries.
        try {
          const pulse = await api('agents/pulse', {}, 'POST', 1600)
          const stamp =
            pulse.pending > 0 && typeof pulse.stamp === 'string' && /^[a-f0-9]{64}$/.test(pulse.stamp)
              ? pulse.stamp
              : null
          pending = {
            state: { ...state, legacy: true, stamp },
            base: state.cursor,
            text: stamp && stamp !== state.stamp ? '有新的团队待办' : '',
            at: now(),
          }
        } catch {}
      }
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
        return checkProgress()
      } catch {
        // Without a reliable local checkpoint a notice could loop indefinitely.
        finished = true
      }
    },
  }

  function checkProgress() {
    if (finished || running || (!pending && now() < next)) return
    const state = read(target)
    if (!enabled(state)) {
      finished = true
      return
    }
    if (pending) {
      const result = pending
      pending = undefined
      if (result.at >= now() - 5 && result.base === state.cursor) {
        finished = !!result.state.idle
        // Throttle disk writes and keep the last successful sync observable.
        const changed =
          result.state.cursor !== state.cursor ||
          result.state.stamp !== state.stamp ||
          !!state.legacy !== !!result.state.legacy
        if (result.text || finished || changed || !state.synced || now() - state.synced >= 60) {
          write(target, {
            ...result.state,
            synced: now(),
            notified: result.text ? now() : state.notified,
          })
        }
        return result.text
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
