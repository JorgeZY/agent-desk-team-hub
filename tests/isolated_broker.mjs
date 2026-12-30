// Local test peer. No model or production credential. The real terminal is
// covered separately through ConPTY. Test traffic uses the actual IPC broker.
import assert from 'node:assert/strict'
import http from 'node:http'
import https from 'node:https'
import fs from 'node:fs'
import { EventEmitter } from 'node:events'
import { Readable } from 'node:stream'
import path from 'node:path'
import { pathToFileURL } from 'node:url'
import { createInterface } from 'node:readline'

const root = pathToFileURL(path.resolve(process.argv[2]) + path.sep)
// Never contact a real provider, including if the machine has credentials.
https.request = (url, opts, handler) => {
  assert(process.env.TEST_PROVIDER_CALLS && url === 'https://openrouter.ai/api/v1/chat/completions')
  const req = new EventEmitter()
  req.end = (bytes) => {
    const raw = bytes.toString('utf8')
    const body = JSON.parse(raw)
    fs.appendFileSync(process.env.TEST_PROVIDER_CALLS, JSON.stringify({
      question: raw.includes('RemoteQuestionMarker1122'),
      private: /NeverRevealRoleNote33884|PrivateProjectMarker66|plug_|sk-or-/.test(raw),
      tools: !!body.tools,
    }) + '\n')
    const msg = { role: 'assistant', content: JSON.stringify({ answer: 'Synthetic', source_ids: [] }) }
    const data = JSON.stringify({ choices: [{ finish_reason: 'stop', message: msg }] })
    const res = Readable.from([Buffer.from(data)])
    handler(Object.assign(res, { headers: { 'content-type': 'application/json' }, statusCode: 200, complete: true }))
  }
  return req
}
if (process.env.TEST_PROVIDER_CALLS) {
  process.env.OPENROUTER_API_KEY = 'sk-or-v1-' + '1'.repeat(64)
  process.env.TEAM_HUB_OPENROUTER_MODEL = 'vendor/test-model'
}
const { handle } = await import(new URL('bin/broker.mjs', root))
const { listen } = await import(new URL('bin/channel.mjs', root))
const { read, configPath } = await import(new URL('lib/local.mjs', root))
const config = read(configPath)
assert(config.url.startsWith('http://127.0.0.1:'))
if (process.env.TEST_ISOLATED_CRASH_ON_REPLY === '1') {
  // The actual server has committed. Crash the disposable reviewer before
  // the application can consume the HTTP response or clear its pending flag.
  const request = http.request
  http.request = (url, opts, handler) => {
    assert.equal(url, config.url + '/api/v1/isolation/action')
    const req = request(url, opts, handler)
    const end = req.end.bind(req)
    req.end = (bytes) => {
      if (JSON.parse(JSON.parse(bytes).payload).op === 'reply') {
        req.prependOnceListener('response', (res) => {
          assert.equal(res.statusCode, 200)
          process.exit(46)
        })
      }
      return end(bytes)
    }
    return req
  }
}
const input = createInterface({ input: process.stdin })
const lines = input[Symbol.asyncIterator]()
const next = async () => JSON.parse((await lines.next()).value)
const reviewer = { key: Buffer.from(await next(), 'hex'), expires: Math.floor(Date.now() / 1000) + 90 }
const output = (value) => console.log(JSON.stringify(value))
const ui = {
  show: (label, data) => output({ label, data }),
  ask: async (label) => { output({ ask: label }); return next() },
  confirm: async (label, data) => { output({ confirm: label, data }); return next() },
}
const finish = await listen(config, reviewer.expires, async (job, ready) => {
  try {
    await handle(job, ready, reviewer, ui, new AbortController().signal)
  } catch {
    output({ rejected: true })
  } finally {
    setImmediate(() => output({ done: true }))
  }
})
input.on('close', finish)
output({ ready: true })
