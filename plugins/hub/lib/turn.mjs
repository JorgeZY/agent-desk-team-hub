// A direct command or a matching, single-use notification grants a bounded
// operation. A successful Skill invocation can consume a grant, never mint one.
import fs from 'node:fs'
import path from 'node:path'
import { awaitingReply, base, check, configPath, forget, hash, HubError, nonce, now, principal, read, write } from './local.mjs'
import { controlFile, current, failWork, lease, promptKey, running, save, stale, ticket, transact, workLimit } from './runtime.mjs'

const denied = '本轮只处理本人指定的 TeamHub 操作，已拦截其他操作。请停下，等待本人另开一轮输入。'
const id = (value) => typeof value === 'string' && /^[a-f0-9]{32}$/.test(value)
const directory = (e) => path.join(base, 'turns', hash(e.session_id.toLowerCase()))
const slot = (e) => path.join(directory(e), promptKey(e) + '.json')
const guard = (e) => path.join(directory(e), promptKey(e) + '.guard')
const fence = (e) => path.join(directory(e), 'restricted.json')
const envelope = (ctx, config) => hash(ctx.proof + '\0' + config.connection)
const phases = new Set(['notice', 'closed', 'reading', 'writing', 'query', 'draft', 'command', 'wake'])

function scopeFor(event) {
  if (!event.session_id || typeof event.session_id !== 'string') return null
  const key = promptKey(event)
  if (key) {
    const file = slot(event)
    const data = read(file)
    if (data !== null || fs.existsSync(file)) {
      check(phases.has(data?.phase), denied)
      return data
    }
    if (fs.existsSync(guard(event))) return { phase: 'notice' }
  }
  // A missing or mismatched ID cannot turn an active restricted turn into
  // an ordinary one. A new ordinary UserPromptSubmit removes this fallback.
  const fallback = read(fence(event))
  if (fallback?.phase === 'notice') return { phase: 'notice' }
  return fallback || fs.existsSync(fence(event)) ? { phase: 'closed' } : null
}

function install(event, grant) {
  check(promptKey(event), denied)
  write(fence(event), { active: true, phase: grant.phase === 'notice' ? 'notice' : 'closed' })
  write(slot(event), grant, true)
}

// Reject tools as soon as either hook recognizes a Hub command, before any
// parsing, policy lookup or pairing. The separate, one-shot slot may narrow
// this to a specific action. A repeated Submit cannot mint a second grant.
export function guardCommand(event) {
  check(promptKey(event) && typeof event.session_id === 'string' && event.session_id, denied)
  write(fence(event), { active: true, phase: 'notice' })
  write(guard(event), { phase: 'notice' })
}

// A control result never needs a job, connection, live lease or unlocked
// runtime. In particular it must be possible to restrict an already stopped route.
export function noticeOnly(event) {
  install(event, { phase: 'notice' })
}

export function cleanTurns(event) {
  const root = directory(event)
  if (!fs.existsSync(root)) return
  // Old prompt files remain as denials for late tool events, even if the
  // pairing disappears. No grants survive a change of runtime instance.
  for (const name of fs.readdirSync(root)) {
    if (!/^[a-f0-9]{64}\.(json|guard|pick|letter)$/.test(name)) continue
    const file = path.join(root, name)
    if (fs.statSync(file).mtimeMs < Date.now() - 86400000) forget(file)
  }
}

function bind(ctx, config, state, event, grant) {
  state.turn = promptKey(event)
  state.binding = nonce(16)
  const scope = {
    ...ticket(state), binding: state.binding, route: envelope(ctx, config),
    since: now(), until: now() + workLimit,
    denials: [], queries: [], ...grant,
  }
  install(event, scope)
  save(ctx, state)
  return scope
}

function live(ctx, config, event, grant) {
  check(grant && promptKey(event) && grant.route === envelope(ctx, config) &&
    grant.since <= now() && grant.until > now(), denied)
  const state = current(ctx, config, grant)
  check(state.turn === promptKey(event) && id(grant.binding) &&
    state.binding === grant.binding && !state.failed, denied)
  if (grant.job) {
    check(running(state) && state.job.id === grant.job, denied)
    if (grant.owner) check(read(controlFile(ctx))?.permit === grant.owner, denied)
  }
  return state
}

// Hold the local slot before asking the Hub to commit. A preparation is
// deliberately not a pending notification and cannot be used by the model.
export function prepareWake(ctx, config, listener, item, charge) {
  return transact(ctx, () => {
    const state = current(ctx, config, listener)
    check(listener.active() && !state.busy && !state.failed && !state.job && !awaitingReply(ctx, state), stale)
    const receipt = nonce(16)
    const job = { id: receipt, since: now(), until: now() + workLimit }
    if (item) {
      const permit = read(controlFile(ctx))?.permit
      check(id(item.id) && id(item.agent) && id(permit) && permit === listener.permit &&
        id(item.operation) && id(item.reservation) && Number.isSafeInteger(item.role_version), stale)
      Object.assign(job, {
        letter: item.id, agent: item.agent, owner: permit, operation: item.operation,
        roleVersion: item.role_version,
      })
    } else {
      check(charge(), '本小时的主动提醒已达上限。')
    }
    state.job = { ...job, pending: !item }
    save(ctx, state)
    current(ctx, config, listener)
    return receipt
  })
}

export function finishWake(ctx, config, listener, receipt, result) {
  return transact(ctx, () => {
    const state = current(ctx, config, listener)
    const job = state.job
    check(listener.active() && !state.busy && !state.failed && running(state) &&
      !awaitingReply(ctx, state) && job.id === receipt && !job.pending &&
      job.owner === listener.permit && job.operation === result.operation &&
      job.agent === result.agent && job.letter === result.id && job.roleVersion === result.role_version &&
      result.state === 'accepted' && id(result.pickup) && Number.isSafeInteger(result.version), stale)
    Object.assign(job, { pending: true, version: result.version, pickup: result.pickup })
    save(ctx, state)
    current(ctx, config, listener)
  })
}

export function abandonWake(ctx, config, listener, receipt, uncertain) {
  transact(ctx, () => {
    const state = current(ctx, config, listener)
    if (state.job?.id !== receipt || state.job.pending) return
    if (uncertain) return failWork(ctx, state)
    state.job = null
    save(ctx, state)
  })
}

export function submitted(event, ctx, config) {
  const prompt = typeof event.prompt === 'string' ? event.prompt.trimStart() : ''
  const hub = prompt.startsWith('/hub:')
  const notification = prompt.startsWith('<task-notification>')
  const marker = notification
    ? /\b(HUB_WAKE|HUB_NOTICE|DESK_WAKE|DESK_NOTICE)\b(?: ([0-9a-f]{32}))?(?: ref=([0-9a-f]{32}))?/.exec(prompt)
    : /^(HUB_WAKE|HUB_NOTICE)\b(?: ([0-9a-f]{32}))?(?: ref=([0-9a-f]{32}))?/.exec(prompt)
  if (!ctx) {
    // A delayed notification must not lose its tool restrictions on disconnect.
    if (marker && notification && promptKey(event)) install(event, { phase: 'closed' })
    else if (!hub && !marker && promptKey(event) && event.session_id && fs.existsSync(fence(event))) forget(fence(event))
    return
  }
  transact(ctx, () => {
    const state = current(ctx, config)
    const key = promptKey(event)
    state.busy = key || 'unknown'
    state.turn = key
    // A delayed duplicate Submit can repeat a prompt ID. It cannot mint
    // the original command expansion or restore its unused permissions.
    state.binding = null
    state.failed = !key
    if (!notification && !marker) state.seen = now()
    const previous = read(lease(ctx))
    if (previous?.instance === state.instance) write(lease(ctx), { ...previous, busy: true })
    if (marker) {
      const [, type, letter, ref] = marker
      const job = state.job
      const match = key && job?.pending && running(state) && ref === job.id &&
        (type === 'HUB_WAKE' ? job.letter && job.letter === letter && read(controlFile(ctx))?.permit === job.owner
          : type === 'HUB_NOTICE' && !job.letter && !letter)
      if (match) {
        state.job.pending = false
        if (!job.letter) state.job = null
        bind(ctx, config, state, event, job.letter ? {
          phase: 'wake', actions: ['read'], letter, agent: job.agent, version: job.version,
          job: job.id, owner: job.owner, since: job.since, until: job.until, draft: true,
        } : { phase: 'notice' })
      } else if (key) {
        bind(ctx, config, state, event, { phase: 'closed' })
      } else {
        write(fence(event), { active: true })
        save(ctx, state)
      }
      return
    }
    state.job = null
    if (key && !hub && fs.existsSync(fence(event))) forget(fence(event))
    save(ctx, state)
  })
}

export function command(event, ctx, config, grant) {
  return transact(ctx, () => {
    const state = current(ctx, config)
    check(promptKey(event) && (!state.busy || state.busy === promptKey(event)), denied)
    check(!state.failed, denied)
    state.seen = now()
    if (grant.start) {
      check(!running(state) && !awaitingReply(ctx, state), '已有任务正在处理或等待审核。')
      state.job = { id: nonce(16), since: now(), until: now() + workLimit, letter: grant.letter }
      grant.job = state.job.id
    }
    return bind(ctx, config, state, event, { phase: 'command', ...grant })
  })
}

function parse(event) {
  const { skill, args } = event.tool_input ?? {}
  check(event.tool_name === 'Skill' && skill === 'hub:run' && typeof args === 'string' &&
    args.length <= 16000 && Object.keys(event.tool_input).every((k) => ['skill', 'args'].includes(k)), denied)
  try {
    const input = JSON.parse(args)
    check(input && typeof input === 'object' && !Array.isArray(input), denied)
    return input
  } catch {
    throw new HubError('hub:run 只接受单个 JSON 对象。')
  }
}

const keys = {
  read: ['letter_id'], reply: ['letter_id', 'version', 'answer', 'source'],
  status: ['letter_id'], inbox: ['view', 'offset'], find: ['query', 'offset'], mine: [],
  accept: ['letter_id', 'version'], decline: ['letter_id', 'version'],
  done: ['letter_id', 'version'], cancel: ['letter_id', 'version'],
}
const queryLimit = 8
function queryKey(input) {
  if (!['mine', 'inbox', 'find', 'status'].includes(input.op)) return null
  const query = (input.query ?? '').trim().normalize('NFKC').toLowerCase()
  return hash(JSON.stringify([input.op, input.view ?? 'pending', query, input.offset ?? 0, input.letter_id]))
}
function validate(scope, input) {
  const { op, letter_id, version } = input
  check(['command', 'draft', 'wake'].includes(scope.phase) &&
    typeof op === 'string' && scope.actions?.includes(op), denied)
  if (Object.hasOwn(keys, op))
    check(Object.keys(input).every((k) => k === 'op' || keys[op].includes(k)), denied)
  if (op === 'inbox') check((input.view ?? 'pending') === scope.view, denied)
  if (op === 'find' && scope.query) check(hash(input.query ?? '') === scope.query, denied)
  const page = queryKey(input)
  if (page) check(scope.queries.length < queryLimit && !scope.queries.includes(page), denied)
  if (scope.target && ['delegate', 'update'].includes(op)) check(input.agent_id === scope.target, denied)
  if (op === 'update' && scope.paused !== undefined)
    check(input.paused === scope.paused &&
      Object.keys(input).every((k) => ['op', 'agent_id', 'version', 'paused'].includes(k)), denied)
  if (['read', 'status', 'reply', 'accept', 'decline', 'done', 'cancel'].includes(op)) {
    check(id(letter_id) && letter_id === scope.letter, denied)
    if (!['read', 'status'].includes(op)) {
      check(Number.isSafeInteger(version) && version > 0 &&
        (scope.version === undefined || version === scope.version), denied)
    }
  }
  if (op === 'reply') {
    check(typeof input.answer === 'string' && input.answer.trim() &&
      (input.source === undefined || typeof input.source === 'string'), denied)
  }
}

export function decision(event, count = false) {
  let scope
  try {
    scope = scopeFor(event)
    const skill = event.tool_name === 'Skill' && event.tool_input?.skill
    const internal = skill === 'hub:run'
    if (!scope && !(typeof skill === 'string' && /^hub:/i.test(skill.trim()))) return
    check(scope && scope.phase !== 'notice' && internal && !event.agent_id && !event.agent_type, denied)
    const input = parse(event)
    validate(scope, input)
    const config = read(configPath)
    check(config, denied)
    live(principal(event, config), config, event, scope)
  } catch {
    // Only the synchronous guard counts attempts. An unreadable or stale
    // restriction has no usable retry budget. Never charge an ordinary turn.
    let halt = count && (!scope || scope.phase === 'notice')
    if (count && scope && !halt) {
      try {
        const config = read(configPath)
        const ctx = principal(event, config)
        transact(ctx, () => {
          const active = scopeFor(event)
          const state = live(ctx, config, event, active)
          if (active.denials.length >= 3) { halt = true; return }
          const key = event.tool_use_id ? hash(event.tool_use_id) : nonce(16)
          if (active.denials.includes(key)) return
          active.denials.push(key)
          if (active.denials.length >= 3) {
            halt = true
            active.phase = 'closed'
            active.actions = []
            if (active.job || active.drafted) failWork(ctx, state)
          }
          write(slot(event), active)
        })
      } catch { halt = true }
    }
    const reason = scope?.phase === 'notice' ? '本次仅提醒，等待本人主动查收。' : denied
    const hookEventName = event.hook_event_name
    const hookSpecificOutput = hookEventName === 'PermissionRequest'
      ? { hookEventName, decision: { behavior: 'deny', message: reason } }
      : { hookEventName, permissionDecision: 'deny', permissionDecisionReason: reason }
    return halt
      ? { continue: false, stopReason: 'TeamHub 已停止本次任务，等待本人核对。', hookSpecificOutput }
      : { hookSpecificOutput }
  }
}

// Reserve the action before issuing HTTP or writing a draft. Concurrent
// PostToolUse calls cannot both observe an unused read or draft permission.
export function claim(event, ctx, config, directInput) {
  const input = directInput ?? parse(event)
  const grant = transact(ctx, () => {
    const scope = scopeFor(event)
    check(scope && !event.agent_id && !event.agent_type, denied)
    live(ctx, config, event, scope)
    validate(scope, input)
    const page = queryKey(input)
    if (page) scope.queries.push(page)
    scope.phase = input.op === 'read' ? 'reading' : page ? 'query' : 'writing'
    scope.claim = nonce(16)
    write(slot(event), scope)
    return scope
  })

  function checkLive() {
    const stored = scopeFor(event)
    check(stored?.claim === grant.claim && stored.phase === grant.phase, stale)
    return live(ctx, config, event, stored)
  }
  function finish(result, stage) {
    return transact(ctx, () => {
      const state = checkLive()
      const next = { ...grant, phase: 'closed', claim: undefined, denials: [] }
      if (grant.phase === 'query') {
        next.phase = 'command'
      } else if (grant.phase === 'reading') {
        const item = result.letter
        check(item.id === grant.letter && item.by_plugin && Number.isSafeInteger(item.version) &&
          (!grant.agent || grant.agent === item.agent_id) &&
          (grant.version === undefined || grant.version === item.version), stale)
        if (grant.draft) {
          check(item.recipient === config.member && item.state === 'accepted' && item.picked_at, stale)
          if (grant.owner) delete state.job.pickup
          next.phase = 'draft'
          next.actions = ['reply']
          next.version = item.version
          next.agent = item.agent_id
          next.roleVersion = item.agent_version
          if (result.local_read && (grant.start || grant.owner)) {
            // Local pickup is complete. A separate explicit reply is needed.
            state.job = null
            delete next.job
            next.phase = 'notice'
            next.actions = []
          }
        }
      } else {
        result = stage()
        if (grant.job) {
          // A completed preview has no live job. Its closed turn still
          // denies every tool and counts consecutive retries independently.
          state.job = null
          delete next.job
          next.drafted = true
        }
      }
      write(slot(event), next)
      save(ctx, state)
      current(ctx, config, grant)
      return result
    })
  }
  function fail() {
    transact(ctx, () => {
      const state = checkLive()
      if (grant.job) failWork(ctx, state)
      write(slot(event), { phase: 'closed', job: grant.job })
    })
  }
  return { input, grant, checkLive, finish, fail }
}
