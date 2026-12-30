// One explicit enrollment per live interactive terminal. Web and touch
// permissions expire together. A lease alone cannot grant permission.
import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import http from 'node:http'
import { timingSafeEqual } from 'node:crypto'
import { awaitingReply, check, forget, hash, HubError, linkPath, nonce, now, read, sign, write } from './local.mjs'
import {
  controlFile, current, enter, failWork, idleLimit, lease, promptKey, routeName, running, runtime,
  safety, save, setStopped, stale, ticket, transact,
} from './runtime.mjs'

export const token = /^[a-f0-9]{32}$/
function previousListener(ctx) {
  try {
    return read(lease(ctx))
  } catch {
    return null
  }
}

function paired(config) {
  try {
    const screen = read(linkPath)
    return screen?.url === config.url && /^screen_[\w-]{43}$/.test(screen.token) ? hash(screen.token) : null
  } catch {
    return null
  }
}

function grant(ctx, state) {
  const data = read(controlFile(ctx))
  if (!state || state.ended || state.failed || state.ambiguous || data?.connection !== state.connection ||
    data?.instance !== state.instance || data?.revision !== state.revision || !token.test(data?.permit))
    return { web: false, screen: null }
  return {
    web: data.web === true,
    screen: /^[a-f0-9]{64}$/.test(data.screen) ? data.screen : null,
    permit: data.permit,
  }
}

// Expiration at the Hub remains the fallback if the terminal is offline.
export async function revoke(previous, config, api) {
  if (!(previous?.web || previous?.device) || previous.connection !== config.connection ||
    !token.test(previous.owner)) return null
  try {
    await api('plugin/control/off', { listener: previous.owner, generation: previous.server }, 'POST', 1000)
    return true
  } catch {
    return false
  }
}

const receipt = (ctx) => path.join(ctx.folder, 'runtime', ctx.tag + '.remote')

// The caller writes the persistent stop marker first, even if the normal
// transaction lock, local state or the remote service is unavailable.
export async function shutdown(ctx, config, api) {
  let previous
  let revision
  try {
    transact(ctx, () => {
      const status = safety(ctx)
      if (!status.stopped) return
      revision = status.revision
      previous = previousListener(ctx)
      forget(lease(ctx))
      forget(controlFile(ctx))
      const state = runtime(ctx)
      if (state) {
        state.ended = true
        state.job = null
        state.busy = null
        save(ctx, state)
      }
    })
    if (!revision) return false
    const acknowledged = await revoke(previous, config, api)
    if (acknowledged !== null) write(receipt(ctx), { revision, acknowledged })
    return acknowledged
  } catch {
    return false
  }
}

export async function control(ctx, config, command, api) {
  check(['', 'status', 'on', 'off', 'stop', 'resume'].includes(command),
    '可用 /hub:control on、off、status、stop、resume 或 start 加完整问题编号。')
  let remote = null
  if (command === 'stop') {
    try {
      setStopped(ctx, false, true)
    } catch {
      throw new HubError('紧急停止未确认。请中断当前回合，核对本机目录权限和停止状态。')
    }
    // A freshly paired route may not have an instance yet.
    try { safety(ctx, true) } catch {}
    remote = await shutdown(ctx, config, api)
    return {
      route: routeName(ctx), stopped: true, enabled: false, web: false, device: false, remote,
      next: (remote === true ? '本机已停，网页已注销。' : '本机已停，远端待核实。') +
        '已发出的请求可能生效，请先查状态。当前 Claude 回合请另行中断。恢复不会重放操作。',
    }
  }
  if (command === 'resume') setStopped(ctx, false, false)
  if (command !== 'off') enter(ctx, config, { reclaim: command === 'on' })
  let previous
  if (command === 'on' || command === 'off') {
    transact(ctx, () => {
      if (command === 'on') {
        const state = current(ctx, config)
        check(!state.ambiguous, stale)
        state.seen = now()
        save(ctx, state)
        const screen = paired(config)
        let old
        try { old = grant(ctx, state) } catch {}
        if (old?.web && old.screen === screen) return
        write(controlFile(ctx), {
          ...ticket(state), connection: config.connection, web: true, screen, permit: nonce(16),
        })
      } else {
        forget(controlFile(ctx))
        const state = runtime(ctx)
        if (state?.job?.owner) {
          state.job = null
          save(ctx, state)
        }
      }
      previous = previousListener(ctx)
      forget(lease(ctx))
    })
    remote = await revoke(previous, config, api)
  }
  const status = safety(ctx, !runtime(ctx))
  const state = runtime(ctx)
  const valid = !status.stopped && state?.revision === status.revision &&
    state.parent === process.ppid && state.connection === config.connection && fresh(state)
  const { web, screen } = grant(ctx, valid ? state : null)
  const device = !!screen && screen === paired(config)
  let remaining
  try {
    const watch = await import('./watch.mjs')
    remaining = watch.watching(ctx, config) ? watch.remaining(ctx, config) : { route: 0, pairing: 0 }
  } catch {}
  if (status.stopped) {
    const last = read(receipt(ctx))
    if (last?.revision === status.revision) remote = last.acknowledged
  }
  return {
    enabled: web || device, web, device, stopped: status.stopped, stop_scope: status.stopScope,
    route: routeName(ctx), last_stop: status.reason, remote, notices_left: remaining,
    active: !!valid && running(state), awaiting_review: !!valid && awaitingReply(ctx, state),
    scope: '当前项目的这个 Claude Code 主会话',
    next: status.stopped
      ? (status.stopScope === 'all' ? '本机全部路由已停，请用独立入口 resume --all 恢复。' :
          '本机已停，请本人核对进度后输入 /hub:control resume。')
      : web
        ? '已在当前终端授权网页交办' + (device ? '和已配对小屏' : '') +
          '。仅处理本人选中的问题，默认在本机阅读终端查看正文。关闭用 /hub:control off，急停用 /hub:control stop。'
        : '未授权交办。需要时在原会话输入 /hub:control on，恢复或重载后需要重新授权。',
  }
}

const fresh = (state) => state.seen <= now() && now() - state.seen < idleLimit

// Async hooks may only join a registered instance. Never infer idleness
// from a late Stop, the life of the parent process, or a previous lease.
export function arm(ctx, config, event, watch = false) {
  if (process.env.CLAUDE_CODE_ENTRYPOINT !== 'cli') return null
  return transact(ctx, () => {
    const state = current(ctx, config)
    if (state.ambiguous || !fresh(state) || state.failed || (state.job && !running(state))) return null
    const stop = event.hook_event_name === 'Stop'
    if (stop) {
      const key = promptKey(event)
      if (!key || state.busy !== key || state.turn !== key || key === state.lastStop) return null
      state.busy = null
      state.turn = null
      state.binding = null
      state.lastStop = key
      if (state.job && !state.job.pending) {
        // A failed or incomplete task never triggers another assignment.
        failWork(ctx, state)
        return null
      }
    }
    const { web, screen, permit } = grant(ctx, state)
    const device = !!screen
    const previous = previousListener(ctx)
    if (!stop && state.lastStop && previous?.instance === state.instance) return null
    if (!web && !device && !watch) {
      if (previous) forget(lease(ctx))
      if (stop) save(ctx, state)
      return null
    }
    const continuing = stop && previous?.instance === state.instance &&
      previous.permit === permit && previous.device === device &&
      previous.web === web && token.test(previous.owner)
    const owner = continuing ? previous.owner : nonce(16)
    const generation = nonce(16)
    const record = {
      ...ticket(state), connection: config.connection, device, web, permit, owner, generation, busy: !!state.busy,
      server: continuing ? previous.server : undefined,
      registering: continuing && previous.registering === true,
    }
    // Retire the previous listener before making this turn idle. If either
    // write fails, the old listener is still busy or has lost its lease.
    write(lease(ctx), record)
    if (stop) save(ctx, state)
    const parent = process.ppid
    const active = () => {
      try {
        if (parent <= 1 || process.ppid !== parent) return false
        process.kill(parent, 0)
        const live = current(ctx, config, record)
        const currentLease = read(lease(ctx))
        const permission = grant(ctx, live)
        return !live.ambiguous && !live.failed && (!live.job || running(live)) &&
          fresh(live) && currentLease?.owner === owner &&
          currentLease.generation === generation && permission.permit === permit &&
          permission.web === web && permission.screen === screen
      } catch {
        return false
      }
    }
    return {
      ...ticket(state), owner, permit, web, active,
      // A matching busy -> idle successor inherits the Hub enrollment.
      // Losing a renewal never turns an old heartbeat into a registration.
      async enroll(api) {
        if (!record.server) {
          // A successor cannot tell whether a previous register reached the
          // Hub. Do not let it displace a newer terminal by registering again.
          check(!record.registering, stale)
          const reply = await api('plugin/control/prepare',
            { listener: owner, protocol: 'handoff-v2' }, 'POST', 2700)
          check(reply.protocol === 'handoff-v2' && token.test(reply.challenge) && active(), stale)
          transact(ctx, () => {
            check(active(), stale)
            record.registering = true
            write(lease(ctx), { ...read(lease(ctx)), registering: true })
          })
          const result = await api('plugin/control/register',
            { listener: owner, challenge: reply.challenge, web, device }, 'POST', 2700)
          transact(ctx, () => {
            check(active() && token.test(result.generation), stale)
            record.server = result.generation
            record.registering = false
            write(lease(ctx), { ...read(lease(ctx)), server: record.server, registering: false })
          })
        }
        return { listener: owner, generation: record.server }
      },
      disable() {
        transact(ctx, () => {
          if (active()) forget(controlFile(ctx))
        })
      },
      inherited() {
        const successor = previousListener(ctx)
        return successor?.owner === owner && successor.generation !== generation
      },
      get device() { return device && screen === paired(config) },
      busy: () => {
        const latest = current(ctx, config, record)
        return !!latest.busy || running(latest)
      },
      holding: () => awaitingReply(ctx, current(ctx, config, record)),
    }
  })
}

function bridge() {
  const port = Number(process.env.AGENT_DESK_PORT || 47824)
  check(Number.isInteger(port) && port > 0 && port < 65536, '无效端口')
  const root = process.env.CLAUDE_CONFIG_DIR || path.join(os.homedir(), '.claude')
  const p = path.join(root, '.agent-desk-interaction-' + port + '.key')
  const stat = fs.lstatSync(p)
  check(
    stat.isFile() && stat.size === 32 && (process.platform === 'win32' || !(stat.mode & 0o077)),
    '无效连接',
  )
  const key = fs.readFileSync(p)
  check(key.length === 32, '无效连接')
  return { port, key }
}

export function exchange(data) {
  return signed(bridge(), 'relay', 'team', data, 1400, 4096)
}

// A permission detail only follows a signed challenge, using the same Bridge
// key. A restart invalidates the ticket as well as the channel.
export function sessionChannel() {
  const endpoint = bridge()
  return (data, replying = false) =>
    signed(endpoint, 'claude', 'claude', data, replying ? 28000 : 400, replying ? 32768 : 512)
}

function signed({ port, key }, route, scope, data, timeout, limit) {
  const id = nonce(16)
  const mac = (scope, bytes) => sign(key, Buffer.concat([Buffer.from(scope + '\0' + id + '\0'), bytes]))
  const body = Buffer.from(JSON.stringify({ ...data, at: now() }))
  return new Promise((resolve, reject) => {
    const fail = () => reject(new Error('Bridge not ready'))
    const req = http.request(
      {
        host: '127.0.0.1',
        port,
        path: '/api/v1/personal/' + route,
        method: 'POST',
        agent: false,
        signal: AbortSignal.timeout(timeout),
        headers: {
          'Content-Type': 'application/json',
          'Content-Length': body.length,
          'X-Agent-Desk-Nonce': id,
          'X-Agent-Desk-MAC': mac(scope + '-request', body),
        },
      },
      (res) => {
        const parts = []
        let size = 0
        res.on('error', fail)
        res.on('data', (b) => {
          size += b.length
          if (size > limit) res.destroy()
          else parts.push(b)
        })
        res.on('end', () => {
          try {
            const result = Buffer.concat(parts)
            const signature = res.headers['x-agent-desk-mac']
            if (
              res.statusCode !== 200 ||
              !/^[a-f0-9]{64}$/.test(signature) ||
              !timingSafeEqual(Buffer.from(signature), Buffer.from(mac(scope + '-result', result)))
            )
              return fail()
            resolve(JSON.parse(result.toString('utf8')))
          } catch {
            fail()
          }
        })
      },
    )
    req.on('error', fail)
    if (route === 'claude') {
      const guard = setTimeout(() => req.destroy(), 150)
      guard.unref()
      req.on('socket', (socket) => socket.once('connect', () => clearTimeout(guard)))
      req.on('close', () => clearTimeout(guard))
    }
    req.end(body)
  })
}
