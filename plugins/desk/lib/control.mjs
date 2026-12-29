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
    write(file(ctx), { connection: config.connection, screen, owner: null })
  }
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
  const data = read(file(ctx))
  if (data?.owner) write(file(ctx), { ...data, busy: true })
}

export function arm(ctx, config, eventName) {
  if (!interactive()) return null
  const data = read(file(ctx))
  if (!valid(data, config)) return null
  const owner = eventName === 'Stop' && token.test(data.owner) ? data.owner : nonce(16)
  const generation = nonce(16)
  write(file(ctx), { ...data, owner, generation, busy: false })
  const parent = process.ppid
  const active = () => {
    if (parent <= 1 || process.ppid !== parent) return false
    try {
      process.kill(parent, 0)
    } catch {
      return false
    }
    const current = read(file(ctx))
    return (
      current?.owner === owner &&
      current.generation === generation &&
      read(configPath)?.connection === config.connection &&
      valid(current, config)
    )
  }
  return { owner, active, busy: () => read(file(ctx))?.busy === true }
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
  const { port, key } = bridge()
  const id = nonce(16)
  const mac = (scope, bytes) => sign(key, Buffer.concat([Buffer.from(scope + '\0' + id + '\0'), bytes]))
  const body = Buffer.from(JSON.stringify({ ...data, at: now() }))
  return new Promise((resolve, reject) => {
    const fail = () => reject(new Error('Bridge not ready'))
    const req = http.request(
      {
        host: '127.0.0.1',
        port,
        path: '/api/v1/personal/relay',
        method: 'POST',
        agent: false,
        signal: AbortSignal.timeout(1400),
        headers: {
          'Content-Type': 'application/json',
          'Content-Length': body.length,
          'X-Agent-Desk-Nonce': id,
          'X-Agent-Desk-MAC': mac('team-request', body),
        },
      },
      (res) => {
        const parts = []
        let size = 0
        res.on('error', fail)
        res.on('data', (b) => {
          size += b.length
          if (size > 4096) res.destroy()
          else parts.push(b)
        })
        res.on('end', () => {
          try {
            const result = Buffer.concat(parts)
            const signature = res.headers['x-agent-desk-mac']
            if (
              res.statusCode !== 200 ||
              !/^[a-f0-9]{64}$/.test(signature) ||
              !timingSafeEqual(Buffer.from(signature), Buffer.from(mac('team-result', result)))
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
    req.end(body)
  })
}
