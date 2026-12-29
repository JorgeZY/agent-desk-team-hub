// Local enrollment and an authenticated, loopback-only conversation with the
// process that owns the serial port. Nothing here accepts model-selected actions.
import fs from 'node:fs'
import path from 'node:path'
import os from 'node:os'
import http from 'node:http'
import { timingSafeEqual } from 'node:crypto'
import { check, configPath, forget, hash, linkPath, nonce, now, read, sign, write } from './local.mjs'

export const token = /^[a-f0-9]{32}$/
const file = (ctx) => path.join(ctx.folder, 'control', ctx.tag + '.json')
// Listener ownership and busy flags must never grant (or restore) a device
// permission. Only the explicit control command writes the permission file.
const lease = (ctx) => path.join(ctx.folder, 'listeners', ctx.tag + '.json')
function paired(config) {
  const screen = read(linkPath)
  return screen?.url === config.url && /^screen_[\w-]{43}$/.test(screen.token) ? hash(screen.token) : null
}
function valid(data, config) {
  return data?.connection === config.connection && data.screen && data.screen === paired(config)
}

export function control(ctx, config, command) {
  check(['', 'status', 'on', 'off'].includes(command), '请输入 /desk:control on、off 或 status。')
  if (command === 'off') forget(file(ctx))
  if (command === 'on') {
    const screen = paired(config)
    check(screen, '请先配对这台 Agent Desk，并在「连接插件」中开启显示详情。')
    write(file(ctx), { connection: config.connection, screen })
  }
  if (command === 'on' || command === 'off') forget(lease(ctx))
  const enabled = !!valid(read(file(ctx)), config)
  return {
    enabled,
    scope: '当前项目的这个 Claude Code 主会话',
    next: enabled
      ? '保持交互式会话打开。本人在小屏确认开始，读完本机草稿后再确认发送。可用 /desk:control off 关闭。'
      : '未授权触屏处理。需要时本人输入 /desk:control on。',
  }
}

// A busy listener may register offers, but cannot wake until Stop. A new
// Claude process gets a new owner even when resuming the same transcript.
// With asyncRewake a long-running hook can keep a print invocation alive.
// Only the interactive terminal may own the listener or put it on hold.
function interactive() {
  return process.env.CLAUDE_CODE_ENTRYPOINT === 'cli'
}

export function pause(ctx) {
  if (!interactive()) return
  const data = read(lease(ctx))
  if (data?.owner) write(lease(ctx), { ...data, busy: true, notice: false })
}

export function noticeTurn(ctx) {
  return interactive() && read(lease(ctx))?.notice === true
}

export function arm(ctx, config, eventName, watch = false) {
  if (!interactive()) return null
  const device = !!valid(read(file(ctx)), config)
  const previous = read(lease(ctx))
  if (!device && !watch) {
    if (previous) forget(lease(ctx))
    return null
  }
  const continuing =
    eventName === 'Stop' && previous?.connection === config.connection &&
    previous.device === device && token.test(previous.owner)
  const owner = continuing ? previous.owner : nonce(16)
  const generation = nonce(16)
  // An idle notice listener has no screen credentials and cannot offer actions.
  const record = { connection: config.connection, device, owner, generation, busy: false, notice: false }
  write(lease(ctx), record)
  const parent = process.ppid
  const active = () => {
    if (parent <= 1 || process.ppid !== parent) return false
    try {
      process.kill(parent, 0)
    } catch {
      return false
    }
    const current = read(lease(ctx))
    return (
      current?.owner === owner &&
      current.generation === generation &&
      read(configPath)?.connection === config.connection &&
      (!device || valid(read(file(ctx)), config))
    )
  }
  return {
    owner,
    device,
    active,
    busy: () => read(lease(ctx))?.busy === true,
    notice: () => write(lease(ctx), { ...record, notice: true }),
  }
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
