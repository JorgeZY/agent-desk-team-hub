// One short-lived capability per original route. No free text, tokens, contents
// or terminal input in the channel. The only possible reply is a fixed ACK.
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'
import { once } from 'node:events'
import { performance } from 'node:perf_hooks'
import {
  base, check, configPath, forget, hash, nonce, now, principal, read, write,
} from '../lib/local.mjs'
import {
  current, promptKey, runtime, safety, save, stale, ticket, transact, workLimit,
} from '../lib/runtime.mjs'
import { command } from '../lib/turn.mjs'

export const id = (s) => typeof s === 'string' && /^[0-9a-f]{32}$/.test(s)
const registry = path.join(base, 'isolated-review.json')
const address = (name) => {
  check(id(name), stale)
  return process.platform === 'win32' ? '\\\\.\\pipe\\teamhub-' + name
    : path.join(os.tmpdir(), 'teamhub-' + name + '.sock')
}
const ttl = 600

export function parse(name, args) {
  check(typeof args === 'string', stale)
  const arg = args.trim()
  if (name === 'control') {
    if (['', 'status', 'stop', 'resume'].includes(arg)) return { op: arg || 'status' }
    const match = /^start ([0-9a-f]{32})$/.exec(arg)
    check(match, stale)
    return { op: 'start', letter: match[1] }
  }
  if (name === 'reply' || (name === 'inbox' && arg)) {
    check(id(arg), stale)
    return { op: name === 'reply' ? 'reply' : 'read', letter: arg }
  }
  check(!arg && ['agent', 'find', 'delegate', 'inbox', 'knowledge'].includes(name), stale)
  return { op: name }
}

export async function dispatch(event, ctx, config, action) {
  const receiver = read(registry)
  check(receiver?.connection === config.connection && receiver.expires > now(), stale)
  const endpoint = address(receiver.name)
  // A's notice phase stops the host at the first attempted tool. This turn
  // can only relay a status, and never owns the separate reviewer's job.
  const grant = command(event, ctx, config, { phase: 'notice', actions: [] })
  const packet = JSON.stringify({
    ...ticket(grant), binding: grant.binding, ...action, session: ctx.session, project: ctx.project,
    job: nonce(16), receiver: receiver.name,
  })
  check(Buffer.byteLength(packet) < 8192, stale)
  transact(ctx, () => {
    const state = current(ctx, config, grant)
    const active = state.isolated
    check(!state.ambiguous && !state.failed && state.turn === promptKey(event) &&
      id(grant.binding) && state.binding === grant.binding &&
      (!active || (active.until <= now() && active.since <= now())), stale)
    state.isolated = { secret: hash(packet), since: grant.since, until: grant.until }
    save(ctx, state)
  })
  try {
    const socket = net.connect(endpoint)
    const ack = await new Promise((resolve, reject) => {
      let reply = ''
      socket.setTimeout(11000, () => socket.destroy(new Error(stale)))
      socket.on('error', reject)
      // Windows named pipes cannot half-close the request side. A single
      // newline frames the JSON while the client waits for the fixed reply.
      socket.on('connect', () => socket.write(packet + '\n'))
      socket.on('data', (chunk) => {
        reply += chunk
        if (reply.length > 8) socket.destroy(new Error(stale))
      })
      socket.on('close', () => resolve(reply))
    })
    check(ack === 'ready', stale)
  } catch (error) {
    // Expire an unclaimed grant on an IPC failure. Never re-enqueue or retry.
    release(ctx, hash(packet))
    throw error
  }
}

function release(ctx, digest) {
  transact(ctx, () => {
    const state = runtime(ctx)
    if (state?.isolated?.secret === digest) {
      delete state.isolated
      save(ctx, state)
    }
  })
}

// Broker has a different parent from the hook. It must not call enter() or
// take ownership of that parent's instance. Recheck the original lease instead.
function claim(config, packet, receiver) {
  const data = JSON.parse(packet)
  check(data.receiver === receiver && id(data.job), stale)
  const ctx = principal({ session_id: data.session, cwd: data.project }, config)
  const secret = hash(packet)
  const started = performance.now()
  let since
  function live() {
    const state = runtime(ctx)
    const status = safety(ctx)
    const lease = state?.isolated
    const configNow = read(configPath)
    check(!status.stopped && status.revision === data.revision &&
      state?.revision === data.revision && state.instance === data.instance &&
      !state.ambiguous && !state.failed && !state.ended && state.parent > 1 &&
      state.connection === config.connection && configNow?.connection === config.connection &&
      configNow.member === config.member && configNow.url === config.url && configNow.token === config.token &&
      lease?.secret === secret && lease.since <= now() && lease.until > now() &&
      performance.now() - started < ttl * 1000, stale)
    process.kill(state.parent, 0)
    return state
  }
  transact(ctx, () => {
    const state = live()
    check(!state.isolated.claimed && id(data.binding) && state.binding === data.binding, stale)
    since = state.isolated.since
    state.isolated.claimed = true
    state.isolated.until = since + ttl
    save(ctx, state)
  })
  return {
    ctx, config, ...ticket(data), job: data.job, op: data.op, letter: data.letter,
    until: since + ttl, live,
    fresh() {
      live()
      check(now() < since + workLimit && performance.now() - started < workLimit * 1000, stale)
    },
    close: () => release(ctx, secret),
  }
}

export async function listen(config, expires, handle) {
  check(!process.env.CLAUDE_PROJECT_DIR, '请从 Claude Code 之外的独立终端启动。')
  const name = nonce(16)
  let busy = false
  const server = net.createServer((socket) => {
    socket.setTimeout(12000, () => socket.destroy())
    socket.on('error', () => socket.destroy())
    let packet = ''
    let complete = false
    socket.setEncoding('utf8')
    socket.on('data', async (chunk) => {
      if (complete) return socket.destroy()
      packet += chunk
      if (Buffer.byteLength(packet) > 8192) return socket.destroy()
      if (!packet.endsWith('\n')) return
      complete = true
      packet = packet.slice(0, -1)
      if (busy || socket.destroyed || expires <= now()) return socket.end('no')
      busy = true
      let job
      try {
        job = claim(config, packet, name)
        await handle(job, () => {
          job.live()
          check(!socket.destroyed && !socket.writableEnded, stale)
          socket.end('ready')
        })
      } catch {
        if (!socket.writableEnded) socket.end('no')
      } finally {
        if (!socket.writableEnded) socket.end('no')
        try { job?.close() } catch {}
        busy = false
      }
    })
  })
  server.maxConnections = 8
  server.listen(address(name))
  await once(server, 'listening')
  try {
    write(registry, { name, connection: config.connection, expires })
  } catch (error) {
    server.close()
    throw error
  }
  return () => {
    server.close()
    if (read(registry)?.name === name) forget(registry)
  }
}
