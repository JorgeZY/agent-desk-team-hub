// Consume approval before sending. Retain a content-free record across a
// crash, timeout, or missing acknowledgement. No automatic delivery retries.
import fs from 'node:fs'
import path from 'node:path'
import { check, forget, hash, HubError, now, read, stillApproved, write } from './local.mjs'
import { transact } from './runtime.mjs'

const folder = (ctx) => path.join(ctx.folder, 'outgoing', ctx.tag)
export function pending(ctx) {
  const root = folder(ctx)
  if (!fs.existsSync(root)) return []
  return fs.readdirSync(root).filter((name) => /^[0-9a-f]{64}\.json$/.test(name)).map((name) => {
    const { op, at, letter } = read(path.join(root, name))
    return { op, at, letter }
  })
}

export function delivery(ctx, api, validate, code, entry) {
  const { plan } = entry
  // A fresh preview gets a new client ID. Do not let it silently retry
  // identical mail while the first submission is still unresolved.
  const key = plan.op === 'delegate' ? hash(JSON.stringify({ ...plan.body, client_id: undefined }))
    : plan.id ?? entry.edit
  const file = path.join(folder(ctx), hash(plan.op + ':' + key) + '.json')
  return async (route, body, method, timeout) => {
    if (body === undefined) {
      validate()
      const result = await api(route)
      validate()
      return result
    }
    const { recheckPolicy } = await import('./privacy.mjs')
    let request
    transact(ctx, () => {
      validate()
      stillApproved(ctx, code, entry)
      check(!fs.existsSync(file), '此项操作结果待核实，请勿重复发送。')
      write(file, { op: plan.op, at: now(), letter: plan.id }, true)
      try {
        // No await between checking the actual outgoing fields and initiating
        // the request. A local rejection must not become an unknown delivery.
        if (['create', 'update', 'delegate', 'reply'].includes(plan.op))
          recheckPolicy(ctx, plan, body)
        validate()
        stillApproved(ctx, code, entry)
        request = api(route, body, method, timeout)
      } catch (error) {
        forget(file)
        throw error
      }
    })
    let result
    try {
      result = await request
    } catch (error) {
      if (error.status >= 400 && error.status < 500 && error.status !== 408) {
        forget(file)
        throw error
      }
      throw new HubError('请求结果待核实。请先查看进度，勿重复发送。')
    }
    forget(file)
    validate()
    return result
  }
}
