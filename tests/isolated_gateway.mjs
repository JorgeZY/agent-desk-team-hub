// ConPTY fixture only. Replace Node's HTTPS transport in this disposable
// reviewer, require the production URL and never forward any request headers.
import assert from 'node:assert/strict'
import http from 'node:http'
import https from 'node:https'
import { syncBuiltinESMExports } from 'node:module'

const port = Number(process.env.TEST_ISOLATED_PORT)
assert(Number.isInteger(port) && port > 1024 && port < 65536)
assert.equal(process.env.OPENROUTER_API_KEY, 'sk-or-v1-' + '0'.repeat(64))
https.request = (url, options, response) => {
  assert.equal(url, 'https://openrouter.ai/api/v1/chat/completions')
  assert.equal(options.headers.Authorization, 'Bearer ' + process.env.OPENROUTER_API_KEY)
  return http.request({
    host: '127.0.0.1', port, method: 'POST', path: '/synthetic', signal: options.signal,
    headers: { 'Content-Length': options.headers['Content-Length'] }, agent: false,
  }, response)
}
syncBuiltinESMExports()
