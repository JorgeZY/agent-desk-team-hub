// The foreground reviewer is the only holder of the independent approval
// credential. Keep jobs, previews, challenges and provider results in memory.
import fs from 'node:fs'
import path from 'node:path'
import { check, forget, hash, nonce, now, read, sign, write } from '../lib/local.mjs'
import { client, liveMode } from '../lib/link.mjs'
import { stale, transact } from '../lib/runtime.mjs'
import { id } from './channel.mjs'
import { add, digest, empty, fields, list, modelInput, policy, revoke, scan, snapshot, text, version } from './policy.mjs'
import { configured, generate } from './openrouter.mjs'

const nothing = () => ({ hash: empty, entries: [], facts: [] })
const pending = (ctx) => path.join(ctx.folder, 'isolated-pending', ctx.tag + '.json')

export async function authorize(config, ui) {
  config.mode = await liveMode(config)
  check(config.mode.isolated, '请先在网页「安全与隐私」开启隔离模式。')
  const api = client(config, {})
  const { code, claim, connection, purpose } = await api('isolation/request', {})
  check(purpose === 'review' && id(connection) && connection === config.connection, stale)
  check(typeof code === 'string' && /^[A-Z2-9]{8}$/.test(code) &&
    typeof claim === 'string' && /^[\w-]{43}$/.test(claim), stale)
  ui.show('独立审核授权 · 网页「连接插件」中选择「授权审核终端」，核对连接编号。本次最长 8 小时。', {
    site: config.url, connection: connection.slice(0, 8), code,
  })
  await ui.ask('完成后按回车')
  const { key, expires } = await api('isolation/authorize', { claim })
  check(typeof key === 'string' && /^[a-f0-9]{64}$/.test(key) &&
    Number.isSafeInteger(expires) && expires > now(), stale)
  return { key: Buffer.from(key, 'hex'), expires }
}

const delivery = (isolated) => isolated === true ? '独立审核' :
  '普通会话，问题和回复可能进入模型及其历史'

function card(c) {
  check(id(c.agent_id) && version(c.version) && id(c.owner), stale)
  return {
    owner: c.owner, owner_name: text(c.owner_name, 64), agent_id: c.agent_id,
    version: c.version, name: text(c.name, 20), mission: text(c.mission, 240),
    project: text(c.project, 32, false, true), skills: c.skills.map((x) => text(x, 16)),
    delivery: delivery(c.isolated),
    paused: c.paused === true, here: c.here === true, plugin_ready: c.plugin_ready === true,
  }
}

async function choose(ui, label, options) {
  check(options.length, '当前没有可选项。')
  options.forEach((v, i) => ui.show(label + ' ' + (i + 1), v))
  const index = await ui.ask('输入序号，回车放弃')
  check(/^[1-9]\d{0,5}$/.test(index) && Number(index) <= options.length, stale)
  return options[Number(index) - 1]
}

function checkBody(ctx, op, body) {
  if (['delegate', 'reply', 'create', 'update'].includes(op)) fields(ctx, op, body)
}

function envelope(item, config, key) {
  check(item.id === key && id(item.sender) && id(item.recipient) &&
    item.sender !== item.recipient && item.by_plugin === true &&
    id(item.agent_id) && version(item.agent_version) && version(item.version), stale)
  const outgoing = item.sender === config.member
  check(outgoing || item.recipient === config.member, stale)
  return {
    letter: key, frozen: item.agent_version, agent: item.agent_id,
    peer: outgoing ? item.recipient : item.sender, active: null,
  }
}

// Do not automatically resubmit after a crash, disconnect or uncertain write.
// The owner can look up progress before explicitly clearing this local warning.
async function send(job, reviewer, op, binding, body, revision, refs, api) {
  const { ctx, config } = job
  const modelStep = op === 'authorize_model' || op === 'redeem_model'
  const writeOperation = !modelStep && !['view', 'read', 'draft'].includes(op)
  const file = pending(ctx)
  const payload = transact(ctx, () => {
    job.live()
    checkBody(ctx, op, body)
    const issued = now()
    const expires = Math.min(issued + 30, reviewer.expires, job.until)
    check(expires > issued, stale)
    const data = JSON.stringify({
      protocol: 'teamhub-review-v2', op, connection: config.connection, member: config.member,
      route: hash(ctx.proof), instance: job.instance, stop: job.revision,
      job: op === 'view' ? nonce(16) : job.job,
      revision, sources: refs().hash, issued, expires, ...binding, body,
    })
    check(Buffer.byteLength(data) <= 24576, stale)
    if (writeOperation) {
      check(!fs.existsSync(file), '有一项结果待核实，请先查看进度。')
      write(file, { op, at: issued, letter: binding.letter, job: job.job }, true)
    }
    return data
  })
  try {
    job.live()
    const signature = sign(reviewer.key, payload)
    const result = await api('isolation/action', { payload, signature }, undefined,
      op === 'redeem_model' ? 1000 : undefined)
    if (writeOperation) forget(file)
    job.live()
    if (modelStep) {
      const { until } = result
      const reserve = op === 'authorize_model'
      const domain = reserve ? 'teamhub-model-ticket-v1' : 'teamhub-model-v2'
      const value = reserve ? result.ticket : result.proof
      check(Number.isSafeInteger(until) && until > now() && until <= JSON.parse(payload).expires &&
        value === sign(reviewer.key, domain + '\n' + signature + '\n' + until), stale)
      return reserve ? { ticket: value, until } : until
    }
    return result
  } catch (error) {
    if (writeOperation && error.status >= 400 && error.status < 500 && error.status !== 408)
      forget(file)
    throw error
  }
}

async function materials(ui, job, roles) {
  const cmd = await ui.ask('授权摘录输入 add，撤销输入 revoke，回车仅查看')
  if (cmd === 'add') {
    const role = await choose(ui, '原会话角色', roles.filter((r) => r.here && !r.paused))
    const peer = await ui.ask('允许接收原文的对方成员 ID')
    check(id(peer) && peer !== job.config.member, stale)
    const label = text(await ui.ask('可公开的来源名'), 46)
    const excerpt = text(await ui.ask('允许逐字分享的项目摘录'), 600, true)
    const days = Number(await ui.ask('有效天数 1–30'))
    scan(job.ctx, [label, excerpt])
    if (await ui.confirm('授权选中后向 OpenRouter 和此成员分享', { role, peer, label, excerpt, days })) {
      add(job, role, peer, label, excerpt, days)
      ui.show('已保存授权摘录')
    }
    return
  }
  const records = list(job).map(({ id, peer, agent, version, label, text, expires }) =>
    ({ id, peer, agent, version, label, text, expires }))
  if (cmd === 'revoke') {
    const item = await choose(ui, '本机授权', records)
    if (await ui.confirm('撤销此摘录', item)) {
      revoke(job, item.id)
      ui.show('已撤销')
    }
  } else ui.show('本机有效摘录', records)
}

async function select(ui, job, role, peer) {
  const available = list(job, role, peer)
  if (!available.length) return nothing
  available.forEach(({ label, text, expires }, i) => ui.show('摘录 ' + (i + 1), { label, text, expires }))
  const line = await ui.ask('选择本次可逐字分享的摘录序号，用空格分隔，回车不选')
  if (!line) return nothing
  const keys = line.split(/\s+/).map((n) => {
    check(/^[1-9]\d{0,2}$/.test(n) && available[Number(n) - 1], stale)
    return available[Number(n) - 1].id
  })
  const original = snapshot(job, role, peer, keys)
  return () => {
    const latest = snapshot(job, role, peer, keys)
    check(latest.hash === original.hash, stale)
    return latest
  }
}

export async function handle(job, ready, reviewer, ui, signal) {
  const { ctx, config, letter } = job
  const api = client(config, ctx)
  const own = { peer: config.member, agent: null, active: null, letter: null, frozen: null }
  const commit = (op, binding, body, revision = 1, refs = nothing) =>
    send(job, reviewer, op, binding, body, revision, refs, api)
  const get = (key) => commit('view', { ...own, letter: key }, { view: 'envelope' })
  const directory = async (mine = false) => {
    const { self, agents } = await commit('view', own, { view: mine ? 'mine' : 'directory' })
    check(self === config.member, stale)
    return agents.map(card).filter((c) => c.plugin_ready && (mine
      ? c.owner === self && c.here : c.owner !== self && !c.paused))
  }
  const active = async (agent) => {
    const role = (await directory(true)).find((c) => c.agent_id === agent && !c.paused)
    check(role, stale)
    return role
  }
  const review = async (op, binding, body, info, refs = nothing) => {
    for (let revision = 1; revision <= 20; revision++) {
      job.live()
      checkBody(ctx, op, body)
      const snapshot = refs()
      const preview = {
        op, ...binding, ...info, body, revision, expires: job.until,
        sources: snapshot.entries.map(({ label }) => label),
      }
      const fingerprint = digest([preview, policy()])
      const editable = ['reply', 'delegate'].includes(op)
      const yes = await ui.confirm('核对最终内容', preview, editable)
      if (yes === 'edit' && editable) {
        const update = op === 'reply'
          ? { answer: await ui.ask('新答复'), source: await ui.ask('新来源，可留空') }
          : { topic: await ui.ask('新标题'), question: await ui.ask('新问题') }
        body = { ...body, ...fields(ctx, op, update) }
        continue
      }
      if (yes !== true) return ui.show('已放弃，未提交')
      check(digest([preview, policy()]) === fingerprint && refs().hash === snapshot.hash, stale)
      // Bind the actual remote version and current role again in the same
      // server transaction as the write, even after a long human review.
      const result = await commit(op, binding, body, revision, refs)
      ui.show('已提交', { id: result.id ?? result.agent_id, state: result.state })
      return
    }
    check(false, stale)
  }
  const draft = async (kind, item, role, binding, refs, recheck) => {
    const settings = configured()
    if (!settings) return null
    if (await ui.ask('手写按回车，使用一次 OpenRouter 起草输入 ai') !== 'ai') return null
    try {
      job.fresh()
      const materials = refs()
      const rules = policy()
      const input = modelInput(ctx, kind, item, role, materials.facts)
      const fingerprint = (model, data) =>
        sign(reviewer.key, JSON.stringify([kind, model, data, materials.hash]))
      const reviewed = fingerprint(settings.model, input)
      if (!await ui.confirm('允许把下列数据发给 OpenRouter 及所选模型供应商', {
        model: settings.model, input,
      })) return null
      await recheck()
      const validate = () => {
        job.fresh()
        check(!signal.aborted && reviewer.expires > now() && policy() === rules &&
          refs().hash === materials.hash && configured()?.model === settings.model, stale)
        check(fingerprint(settings.model, modelInput(ctx, kind, item, role, materials.facts)) === reviewed, stale)
      }
      // A delayed reservation is not authority to send. Redeem it once, with
      // the exact same input, only after checking the local job again.
      const authorize = async (model, actual) => {
        validate()
        check(fingerprint(model, actual) === reviewed, stale)
        const body = { kind, input_hash: reviewed, version: kind === 'reply' ? item.version : null }
        const permit = await commit('authorize_model', binding, body, 1, refs)
        validate()
        check(permit.until > now(), stale)
        const requestedAt = performance.now()
        const until = await commit('redeem_model', binding, { ...body, ticket: permit.ticket }, 1, refs)
        check(until <= permit.until, stale)
        return { until, requestedAt }
      }
      const value = await generate(ctx, kind, item, role, materials, validate, signal, authorize)
      validate()
      await recheck()
      return value
    } catch {
      job.live()
      ui.show('没有可用的隔离草稿。未自动重试或交给开发会话。')
      return null
    }
  }
  job.fresh()
  check(reviewer.expires > now() && !signal.aborted, stale)
  const uncertain = read(pending(ctx))
  if (uncertain && !['inbox', 'read'].includes(job.op))
    return ui.show('上次请求结果待核实，请先用 /hub:inbox 查看进度。')
  if (!letter) ready()
  ui.show('TeamHub · 本机审核', { project: ctx.project, op: job.op, letter })

  if (job.op === 'knowledge') return materials(ui, job, await directory(true))
  if (job.op === 'agent') {
    const roles = await directory(true)
    ui.show('当前角色', roles)
    const op = await ui.ask('新建输入 create，修改输入 update，回车结束')
    if (!['create', 'update'].includes(op)) return
    const old = op === 'update' ? await choose(ui, '角色', roles) : null
    const body = fields(ctx, op, {
      name: await ui.ask('公开角色名'), project: await ui.ask('公开项目简称，可留空'),
      mission: await ui.ask('公开职责'), skills: (await ui.ask('专长，用逗号分隔')).split(/[,，]/),
    })
    if (old) {
      own.agent = old.agent_id
      body.version = own.active = old.version
      const status = await ui.ask('启用输入 on，暂停输入 off')
      check(['on', 'off'].includes(status), stale)
      body.paused = status === 'off'
    }
    return review(op, own, body, {})
  }
  if (job.op === 'find') return ui.show('可提问的角色', await directory())
  if (job.op === 'delegate') {
    const role = await choose(ui, '目标角色', await directory())
    const item = fields(ctx, 'delegate', {
      topic: await ui.ask('标题'), question: await ui.ask('问题'),
    })
    const recheck = async () => {
      const current = (await directory()).find((c) => c.agent_id === role.agent_id)
      check(current && digest(role) === digest(current), stale)
    }
    const binding = { ...own, peer: role.owner, agent: role.agent_id, active: role.version }
    const candidate = await draft('delegate', item, role, binding, nothing, recheck)
    return review('delegate', binding,
      { ...(candidate ?? item), agent_id: role.agent_id, agent_version: role.version,
        client_id: nonce(16), ttl: 24 }, { to: role })
  }
  if (job.op === 'inbox') {
    let offset = 0
    let rows
    do {
      rows = await commit('view', own, { view: 'progress', offset })
      ui.show('信封 · 只在此终端展示', rows.items.map((v) => ({
        id: v.id, direction: v.direction, state: v.state, from: v.sender, to: v.recipient,
        peer: v.peer, role: v.agent_name, topic: v.topic, version: v.version,
        ...(v.delivery_hold ? { delivery: '已暂停，请在网页问答核对处理方式' } : {}),
      })))
      offset += 25
    } while (rows.more && await ui.ask('下一页输入 next') === 'next')
    if (uncertain) {
      if (await ui.confirm('我已核实上次结果，清除提醒。不会重发', uncertain)) {
        job.live()
        check(digest(read(pending(ctx))) === digest(uncertain), stale)
        forget(pending(ctx))
      }
      return
    }
    const op = await ui.ask('婉拒输入 decline，撤回输入 cancel，完成输入 done，回车结束')
    if (!['decline', 'cancel', 'done'].includes(op)) return
    const key = await ui.ask('完整信件 ID')
    check(id(key), stale)
    const item = await get(key)
    const binding = envelope(item, config, key)
    check(item.allowed.includes(op), stale)
    return review(op, binding, { version: item.version },
      { peer_name: item.peer, role: item.agent_name, topic: item.topic })
  }

  check(id(letter) && ['read', 'reply', 'start'].includes(job.op), stale)
  const before = await get(letter)
  const binding = envelope(before, config, letter)
  const incoming = before.recipient === config.member
  const role = incoming ? await active(binding.agent) : null
  if (incoming) binding.active = role.version
  else check(job.op === 'read', stale)
  const op = job.op === 'reply' ? 'draft' : job.op
  job.fresh()
  const item = await commit(op, binding, { version: before.version })
  check(item.id === letter && item.sender === before.sender && item.recipient === before.recipient &&
    item.agent_id === binding.agent && item.agent_version === binding.frozen &&
    version(item.version) && (incoming ? item.state === 'accepted' && item.picked_at :
      ['replied', 'done'].includes(item.state)), stale)
  ready()
  ui.show('来信内容仅供本人阅读', { peer: before.peer, ...item })
  if (job.op === 'read') return
  const recheck = async () => {
    const latest = await get(letter)
    check(!latest.delivery_hold && latest.version === item.version && latest.state === 'accepted' && latest.picked_at &&
      latest.agent_id === binding.agent && latest.agent_version === binding.frozen &&
      latest.sender === binding.peer && latest.recipient === config.member &&
      (await active(binding.agent)).version === binding.active, stale)
  }
  let refs = nothing
  let candidate
  if (binding.active === binding.frozen && configured()) {
    refs = await select(ui, job, role, binding.peer)
    candidate = await draft('reply', item, role, binding, refs, recheck)
  }
  if (!candidate) {
    const answer = await ui.ask('手写答复，回车放弃')
    if (!answer) return
    candidate = fields(ctx, 'reply', { answer, source: await ui.ask('来源，可留空') })
  }
  await recheck()
  return review('reply', binding, { ...candidate, version: item.version, draft_version: 0 },
    { peer_name: before.peer, delivery: delivery(before.peer_isolated),
      role: item.agent_name, topic: item.topic }, refs)
}
