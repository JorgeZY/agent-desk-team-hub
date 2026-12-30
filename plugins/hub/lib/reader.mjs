// One body, one user-selected ID, one terminal. No transcript, content cache,
// background child or network listener. The caller already holds a read grant.
import net from 'node:net'
import os from 'node:os'
import path from 'node:path'
import { once } from 'node:events'
import { timingSafeEqual } from 'node:crypto'
import { base, check, configPath, forget, hash, nonce, now, read, sign, write } from './local.mjs'

const invalid = '请在独立终端重新打开本机阅读器。'
const id = (s) => typeof s === 'string' && /^[0-9a-f]{32}$/.test(s)
const file = (key) => path.join(base, 'readers', hash(key) + '.json')
const address = (name) => {
  check(id(name), invalid)
  return process.platform === 'win32' ? '\\\\.\\pipe\\teamhub-view-' + name
    : path.join(os.tmpdir(), 'teamhub-view-' + name + '.sock')
}
const proof = (config, key, name, challenge, data) =>
  sign(config.token, JSON.stringify(['view-v1', config.connection, key, name, challenge, data]))
const same = (a, b) => typeof b === 'string' && /^[0-9a-f]{64}$/.test(b) &&
  timingSafeEqual(Buffer.from(a, 'hex'), Buffer.from(b, 'hex'))

// Line-delimited JSON, with a total deadline (including partial frames).
function wire(socket) {
  const timer = setTimeout(() => socket.destroy(), 1800)
  socket.once('close', () => clearTimeout(timer))
  socket.on('error', () => socket.destroy())
  socket.setEncoding('utf8')
  return async () => {
    const input = socket.iterator({ destroyOnReturn: false })
    let line = ''
    for await (const chunk of input) {
      line += chunk
      check(line.length <= 60000, invalid)
      if (line.endsWith('\n')) return JSON.parse(line)
    }
    throw Error(invalid)
  }
}

export async function forward(config, letter, validate) {
  const key = letter.id
  check(id(key), invalid)
  const target = read(file(key))
  if (!target || target.connection !== config.connection || target.until <= now()) return false
  const socket = net.createConnection(address(target.name))
  try {
    const receive = wire(socket)
    const challenge = nonce(16)
    socket.write(JSON.stringify(challenge) + '\n')
    check(same(proof(config, key, target.name, challenge, 'reader'), await receive()), invalid)
    // Neither private role instructions nor data from a second letter can
    // enter the viewer. Recheck stop, turn and connection at handover.
    const { topic, mission, question, answer, source } = letter
    const body = JSON.stringify({ id: key, topic, mission, question, answer, source })
    const signature = proof(config, key, target.name, challenge, body)
    validate()
    check(target.until > now(), invalid)
    socket.write(JSON.stringify({ body, signature }) + '\n')
    return (await receive()) === true
  } finally {
    socket.destroy()
  }
}

export async function view(key, ready, display) {
  const config = read(configPath)
  check(id(key) && id(config?.connection) && config.token, invalid)
  const name = nonce(16)
  const until = now() + 120
  const sockets = new Set()
  let done
  const finished = new Promise((resolve) => { done = resolve })
  let shown = false
  const server = net.createServer(async (socket) => {
    sockets.add(socket)
    socket.once('close', () => sockets.delete(socket))
    try {
      const receive = wire(socket)
      const challenge = await receive()
      check(id(challenge), invalid)
      socket.write(JSON.stringify(proof(config, key, name, challenge, 'reader')) + '\n')
      const { body, signature } = await receive()
      check(typeof body === 'string' && same(proof(config, key, name, challenge, body), signature), invalid)
      const item = JSON.parse(body)
      check(!shown && item.id === key && until > now() &&
        read(configPath)?.connection === config.connection && read(file(key))?.name === name, invalid)
      shown = true
      display(item)
      socket.end('true\n', () => done(true))
    } catch {
      socket.destroy()
    }
  })
  server.maxConnections = 2
  const timer = setTimeout(() => done(false), 120000)
  try {
    server.listen(address(name))
    await once(server, 'listening')
    server.on('error', () => done(false))
    write(file(key), { name, until, connection: config.connection })
    ready()
    check(await finished, invalid)
  } finally {
    clearTimeout(timer)
    server.close()
    for (const socket of sockets) socket.destroy()
    if (read(file(key))?.name === name) forget(file(key))
  }
}
