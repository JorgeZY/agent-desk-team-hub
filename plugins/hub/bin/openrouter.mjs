// Only the trusted terminal owns network transport and the OpenRouter key.
// The worker receives neither. Never inherit plugin credentials, Node flags,
// proxies, checkout settings or Claude sessions.
import { spawn } from 'node:child_process'
import { once } from 'node:events'
import fs from 'node:fs'
import https from 'node:https'
import os from 'node:os'
import path from 'node:path'
import { fileURLToPath } from 'node:url'
import { check, HubError, now } from '../lib/local.mjs'
import { candidate, modelInput } from './policy.mjs'

const endpoint = 'https://openrouter.ai/api/v1/chat/completions'
const worker = fileURLToPath(new URL('./worker.mjs', import.meta.url))
const unavailable = '隔离起草未完成。请检查模型、权限和授权资料，可改为手写。'
const fail = () => new HubError(unavailable)
const max = 128 * 1024

export function configured(env = process.env) {
  const model = env.TEAM_HUB_OPENROUTER_MODEL
  // Also accept the documented Claude Code gateway environment, but never
  // send an unrelated Anthropic credential, load dotfiles or run a helper.
  const gateway = /^https:\/\/openrouter\.ai\/api\/?$/.test(env.ANTHROPIC_BASE_URL)
  const key = env.OPENROUTER_API_KEY ?? (gateway ? env.ANTHROPIC_AUTH_TOKEN : undefined)
  if (!/^sk-or-v1-[a-f0-9]{64}$/.test(key) ||
    !/^[a-z0-9][a-z0-9_.-]{0,47}\/[a-z0-9][a-z0-9_.-]{0,95}$/.test(model) ||
    model.startsWith('openrouter/') || !process.allowedNodeEnvironmentFlags.has('--allow-net') ||
    !process.allowedNodeEnvironmentFlags.has('--permission')) return null
  return { key, model }
}

function post(settings, body, signal) {
  const bytes = Buffer.from(JSON.stringify(body))
  check(bytes.length < 48 * 1024, unavailable)
  return new Promise((resolve, reject) => {
    // No redirect handling, alternate origins, tools, retries or arbitrary headers.
    const req = https.request(endpoint, {
      method: 'POST', agent: false, signal, rejectUnauthorized: true,
      headers: {
        Authorization: 'Bearer ' + settings.key,
        'Content-Type': 'application/json', 'Content-Length': bytes.length,
        Accept: 'application/json', 'Accept-Encoding': 'identity',
      },
    }, (res) => {
      const chunks = []
      let size = 0
      res.on('error', () => reject(fail()))
      if (res.statusCode !== 200 || !/^application\/json(?:;|$)/i.test(res.headers['content-type'])) {
        res.destroy()
        return reject(fail())
      }
      res.on('data', (p) => {
        size += p.length
        if (size > max) res.destroy(fail())
        else chunks.push(p)
      })
      res.on('end', () => {
        try {
          check(res.complete && size <= max, unavailable)
          resolve(JSON.parse(new TextDecoder('utf-8', { fatal: true }).decode(Buffer.concat(chunks))))
        } catch { reject(fail()) }
      })
    })
    req.on('error', () => reject(fail()))
    req.end(bytes)
  })
}

function exchange(child, job, settings, signal, validate, authorize) {
  return new Promise((resolve, reject) => {
    let buffer = ''
    let phase = 0
    let answer
    let size = 0
    const stop = () => reject(fail())
    signal.addEventListener('abort', stop, { once: true })
    child.stdin.on('error', stop)
    child.stdout.on('error', stop)
    child.stdout.setEncoding('utf8')
    child.stdout.on('data', async (chunk) => {
      try {
        size += Buffer.byteLength(chunk)
        check(size <= max && !signal.aborted, unavailable)
        buffer += chunk
        if (!buffer.includes('\n')) return
        check(buffer.indexOf('\n') === buffer.length - 1, unavailable)
        const value = JSON.parse(buffer)
        buffer = ''
        if (phase === 0) {
          phase = 1
          check(value.messages?.length === 2 && value.messages[0].role === 'system' &&
            value.messages[1].role === 'user' &&
            value.messages[1].content === JSON.stringify(job.input), unavailable)
          const started = performance.now()
          const { until, requestedAt } = await authorize(settings.model, job.input)
          validate()
          // Check the complete round trip, including IPC and local revalidation.
          // A slow or suspended terminal must not use a delayed dispatch proof.
          const at = performance.now()
          check(!signal.aborted && phase === 1 && Number.isSafeInteger(until) && now() < until &&
            Number.isFinite(requestedAt) && started <= requestedAt && requestedAt <= at &&
            at - requestedAt < 1000 && at - started < 5000, unavailable)
          const completion = await post(settings, {
            model: settings.model, messages: value.messages, response_format: value.response_format,
            stream: false, max_tokens: 2048,
            provider: {
              require_parameters: true, allow_fallbacks: false, data_collection: 'deny', zdr: true,
            },
            plugins: [{ id: 'web', enabled: false }, { id: 'response-healing', enabled: false }],
          }, signal)
          validate()
          check(!signal.aborted, unavailable)
          phase = 2
          child.stdin.end(JSON.stringify(completion) + '\n')
        } else {
          check(phase === 2, unavailable)
          phase = 3
          answer = value
        }
      } catch { stop() }
    })
    child.on('close', (code) => {
      signal.removeEventListener('abort', stop)
      if (code === 0 && phase === 3 && !buffer && !signal.aborted) resolve(answer)
      else stop()
    })
    child.stdin.write(JSON.stringify(job) + '\n')
  })
}

export async function generate(ctx, kind, item, role, selection, validate, cancellation, authorize) {
  const settings = configured()
  check(settings && typeof authorize === 'function', unavailable)
  const input = modelInput(ctx, kind, item, role, selection.facts)
  validate()
  const controller = new AbortController()
  const signal = AbortSignal.any([controller.signal, cancellation, AbortSignal.timeout(60000)])
  const cwd = fs.mkdtempSync(path.join(os.tmpdir(), 'hub-'))
  let child
  let closed
  try {
    signal.throwIfAborted()
    const env = process.platform === 'win32' ? { SystemRoot: process.env.SystemRoot } : {}
    child = spawn(process.execPath, [
      '--permission', '--allow-fs-read=' + worker, '--disable-proto=throw',
      '--disallow-code-generation-from-strings', worker,
    ], { env, cwd, windowsHide: true, stdio: ['pipe', 'pipe', 'ignore'] })
    closed = once(child, 'close').catch(() => null)
    const answer = await exchange(child, { kind, input }, settings, signal, validate, authorize)
    validate()
    return candidate(ctx, kind, answer, selection.entries)
  } catch {
    throw fail()
  } finally {
    controller.abort()
    if (child && child.exitCode === null) child.kill()
    await closed
    fs.rmdirSync(cwd)
  }
}
