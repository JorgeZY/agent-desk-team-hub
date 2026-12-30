import { check, HubError, nonce, notesFor, remember } from './local.mjs'
import { portrait, randomPortrait } from './portrait.mjs'
import { validAvatar } from './avatar.mjs'
import { approvedMail, checkedPolicy, modelText, publicData, recheckPolicy } from './privacy.mjs'

const keys = /^[0-9a-f]{32}$/
const clean = (value) =>
  typeof value === 'string' && !/[\x00-\x08\x0b-\x1f\x7f\u202a-\u202e\u2066-\u2069]/.test(value)
function string(value, n, optional = false, multiline = false) {
  if (optional && value === undefined) return ''
  check(
    clean(value) &&
      [...value.trim()].length <= n &&
      (optional || value.trim()) &&
      (multiline || !/[\n\t]/.test(value)),
    '文字格式或长度不符，请检查预览字段。',
  )
  return value.trim()
}
function id(value) {
  check(typeof value === 'string' && keys.test(value), '请使用完整公开 ID。')
  return value
}
function number(value, max = 2147483647, min = 1) {
  check(Number.isSafeInteger(value) && value >= min && value <= max, '版本、页码或时限不正确。')
  return value
}
function role(data) {
  const skill = data.skills
  check(Array.isArray(skill) && skill.length && skill.length <= 8, '请提供 1 至 8 项专长。')
  const project = string(data.project, 32, true)
  check(!/[\/\\:]/.test(project), '只使用简短公开别名，不要填写项目路径。')
  let avatar = data.avatar ?? null
  if (avatar && typeof avatar === 'object') avatar = portrait(avatar).key
  check(avatar === null || validAvatar(avatar), '可留空随机生成，或提供符合头像规范的人物造型或像素图。')
  return {
    name: string(data.name, 20),
    mission: string(data.mission, 240),
    project,
    skills: [...new Set(skill.map((x) => string(x, 16)))],
    avatar,
  }
}
const processing = (isolated) => typeof isolated === 'boolean'
  ? { delivery: isolated ? '独立审核' : '普通会话，内容可能进入模型历史' } : {}

function other(card) {
  const { agent_id, owner_name, name, mission, skills, project, version } = card
  return {
    agent_id, owner_name: modelText(owner_name), name: modelText(name), mission: modelText(mission),
    skills: skills.map(modelText), project: modelText(project), version,
    ...processing(card.isolated),
  }
}

// A response can contain history, an old draft or fields from a newer Hub.
// Only the listed envelope fields and the explicitly requested content enter Claude.
function mail(item, content = false) {
  const result = { id: id(item.id), state: item.state, version: number(item.version) }
  for (const field of ['by_plugin', 'sender', 'recipient', 'agent_id', 'agent_version', 'direction',
    'picked_at', 'sent', 'accepted', 'expires', 'updated']) {
    const value = item[field]
    if (value == null || ['number', 'boolean', 'string'].includes(typeof value)) result[field] = value
  }
  if (Array.isArray(item.allowed))
    result.allowed = item.allowed.filter((op) => ['accept', 'decline', 'cancel', 'done'].includes(op))
  if (['isolation_required', 'peer_suspended', 'mode_changed'].includes(item.delivery_hold))
    result.delivery_hold = item.delivery_hold
  for (const field of ['peer', 'agent_name', 'project']) result[field] = modelText(item[field])
  if (content) result.topic = modelText(item.topic)
  if (content)
    for (const field of ['mission', 'question', 'answer', 'source']) result[field] = modelText(item[field])
  return result
}
function own(card) {
  return {
    ...other(card),
    paused: card.paused,
    here: card.here,
    avatar: card.avatar,
    plugin_ready: card.plugin_ready,
  }
}
function rank(card, parts) {
  let score = 0
  const fields = [card.name, ...card.skills, card.project, card.owner_name, card.mission].map((s) =>
    s.toLowerCase(),
  )
  for (const part of parts) {
    if (part === card.agent_id) score += 100
    else if (fields.includes(part)) score += 8
    else if (fields.some((s) => s.includes(part))) score += 3
    else if (fields.some((s) => s.length >= 2 && part.includes(s))) score += 1
  }
  return score
}

export async function activeRole(api, agent) {
  const { agents } = await api('agents?mine=true')
  const role = agents.find((a) => a.agent_id === id(agent) && a.here && a.plugin_ready && !a.paused)
  check(role, '原角色已暂停或不可用，请本人核对。')
  return number(role.version)
}

export async function recheckReply(api, plan) {
  const letter = await api('plugin/' + id(plan.id) + '/envelope')
  check(keys.test(plan.draft) && letter.id === plan.id && letter.by_plugin && letter.state === 'accepted' && letter.picked_at &&
    letter.version === plan.body.version && letter.agent_id === plan.agent &&
    letter.agent_version === plan.frozen && await activeRole(api, plan.agent) === plan.roleVersion,
  '角色、信件或答复版本已变更，请重新预览。')
}

// Both proofs stay in the hook. A hub:run argument can select neither a
// connection, a source surface, a reservation nor a pickup credential.
export async function reserve(api, item, intent, operation, device = {}) {
  const result = await api('plugin/' + id(item.id) + '/reserve', {
    operation: id(operation), intent, version: number(item.version),
    role_version: number(item.role_version), stage: item.stage, ...device,
  })
  check(result.id === item.id && result.operation === operation && result.agent === item.agent &&
    result.version === item.version && result.role_version === item.role_version, '预留已失效。')
  return result
}

export async function confirmStart(api, item) {
  const path = 'plugin/' + id(item.id) + '/confirm'
  const proof = { operation: id(item.operation), reservation: id(item.reservation) }
  let result
  try {
    result = await api(path, proof)
  } catch (error) {
    if (error.status >= 400 && error.status < 500 && error.status !== 408) throw error
    throw new HubError('交接结果待核实。请先查看这封信的进度，不要自动重试。')
  }
  check(!result.duplicate && result.id === item.id && result.operation === item.operation &&
    result.agent === item.agent && result.role_version === item.role_version &&
    Number.isSafeInteger(result.version) && result.version > 0 && id(result.pickup),
  '本次交接未获新许可，请核对进度。')
  return result
}

export async function propose(ctx, config, api, input, pickup) {
  const { op } = input
  const stage = (plan, description) => {
    if (['create', 'update', 'delegate', 'reply'].includes(plan.op))
      plan.terms = checkedPolicy(ctx, plan.body, plan.notes)
    return { plan, description }
  }
  if (op === 'avatar') {
    const { key, description } = portrait(input)
    const me = await api('me')
    const body = { avatar: key, version: number(me.version) }
    return stage({ op, body }, { op, name: me.name, ...description })
  }
  if (op === 'mine') {
    const data = await api('agents?mine=true')
    return { roles: data.agents.map(own) }
  }
  if (op === 'find') {
    const parts = string(input.query, 80, true)
      .toLowerCase()
      .split(/[\s,，、]+/)
      .filter(Boolean)
    const data = await api('agents') // Keep the search phrase on this machine.
    const cards = data.agents
      .filter((a) => a.plugin_ready && a.owner !== data.self && !a.paused)
      .map((card) => ({ card, n: rank(card, parts) }))
      .filter((hit) => !parts.length || hit.n)
      .sort((a, b) => b.n - a.n)
    const offset = number(input.offset ?? 0, 1000000, 0)
    return {
      agents: cards.slice(offset, offset + 20).map((x) => other(x.card)),
      more: cards.length > offset + 20,
    }
  }
  if (op === 'create' || op === 'update') {
    const data = await api('agents?mine=true')
    const current = op === 'update' ? data.agents.find((a) => a.agent_id === id(input.agent_id)) : null
    if (op === 'update') {
      check(current?.here, '仅在角色原会话里修改。')
      check(current.version === number(input.version), '先重新核对名片和版本。')
    }
    const body = role({ ...current, ...input })
    if (op === 'create' && !body.avatar) {
      const same = data.agents.find((a) => a.here && a.name === body.name)
      body.avatar = same?.avatar ?? randomPortrait(new Set(data.agents.map((a) => a.avatar)))
    }
    if (current) {
      body.version = current.version
      body.paused = input.paused ?? current.paused
      check(typeof body.paused === 'boolean', '暂停状态必须为布尔值。')
    }
    const notes =
      input.instructions === undefined ? undefined : string(input.instructions, 1800, true, true)
    if (op === 'create' && notes !== undefined) {
      const same = data.agents.find((a) => a.here && a.name === body.name)
      check(!same || notesFor(ctx, same.agent_id, same.version) === notes,
        '同名角色已存在，更新私有说明请用 /hub:agent 修改 加角色 ID。')
    }
    return stage(
      { op, id: current?.agent_id, body, notes },
      {
        op,
        agent_id: current?.agent_id,
        public_card: body,
        local_instructions: notes === undefined ? '保持原样，仅本机保存' : notes,
      },
    )
  }
  if (op === 'delegate') {
    const key = id(input.agent_id)
    const content = publicData(ctx, {
      topic: string(input.topic, 60),
      question: string(input.question, 2000, false, true),
    })
    const { agents, self } = await api('agents')
    const card = agents.find((a) => a.plugin_ready && a.agent_id === key && !a.paused && a.owner !== self)
    check(card && card.version === number(input.agent_version), '目标不可用或已变更，请重新查找。')
    // The visitor is cosmetic. Replies always go to the session that confirms this plan.
    let visitor
    if (input.from_agent_id !== undefined || input.from_agent_version !== undefined) {
      const from = id(input.from_agent_id)
      visitor = agents.find(
        (a) => a.agent_id === from && a.owner === self && a.here && a.plugin_ready && !a.paused,
      )
      check(
        visitor && visitor.version === number(input.from_agent_version),
        '请选择当前会话中自己的可用 Agent，核对名称与版本后再送信。',
      )
    }
    const body = {
      agent_id: key,
      agent_version: card.version,
      ...(visitor ? { from_agent_id: visitor.agent_id, from_agent_version: visitor.version } : {}),
      ...content,
      ttl: number(input.ttl ?? 24, 168),
      client_id: nonce(16),
    }
    return stage(
      { op, body },
      {
        op,
        visitor: visitor ? '我的 Agent · ' + visitor.name : '我的个人形象',
        to: other(card),
        topic: body.topic,
        question: body.question,
        hours: body.ttl,
      },
    )
  }
  if (op === 'inbox') {
    const offset = number(input.offset ?? 0, 1000000, 0)
    const view = input.view ?? 'pending'
    check(['pending', 'progress'].includes(view), '请选择待办或进度。')
    const result = await api('plugin/inbox?offset=' + offset + '&view=' + view)
    return { items: result.items.map((item) => mail(item)), more: !!result.more }
  }
  if (op === 'status') {
    return mail(await api('plugin/' + id(input.letter_id) + '/envelope'))
  }
  if (op === 'read') {
    const key = id(input.letter_id)
    check(pickup, '请本人指定要打开的信件。')
    const item = await api('letters/' + key + '/read', pickup)
    const incoming = item.recipient === config.member
    const letter = mail(item, incoming)
    if (!incoming) {
      letter.answer = modelText(item.answer)
      letter.source = modelText(item.source)
    }
    return {
      letter,
      local_instructions: incoming ? modelText(notesFor(ctx, item.agent_id, item.agent_version)) : '',
    }
  }
  if (op === 'reply') {
    const key = id(input.letter_id)
    const body = publicData(ctx, {
      version: number(input.version),
      draft_version: 0,
      answer: string(input.answer, 4000, false, true),
      source: string(input.source, 300, true, true),
    })
    const letter = await api('plugin/' + key + '/envelope')
    check(
      letter.id === key &&
        letter.by_plugin &&
        letter.recipient === config.member &&
        letter.state === 'accepted' &&
        letter.picked_at &&
        letter.version === body.version,
      '请先在原会话打开已确认的问题并核对版本。',
    )
    const roleVersion = await activeRole(api, letter.agent_id)
    const { draft } = await api('plugin/' + key + '/draft', {
      version: body.version, role_version: roleVersion,
    })
    return stage(
      { op, id: key, body, agent: letter.agent_id, frozen: number(letter.agent_version),
        roleVersion, draft: id(draft) },
      {
        op,
        letter_id: key,
        to: letter.sender,
        ...processing(letter.peer_isolated),
        ...(process.env.TEAM_HUB_ALLOW_MODEL_CONTEXT === '1' ? { topic: modelText(letter.topic) } : {}),
        as: modelText(letter.agent_name),
        answer: body.answer,
        source: body.source,
      },
    )
  }
  if (['accept', 'decline', 'done', 'cancel'].includes(op)) {
    const key = id(input.letter_id)
    const version = number(input.version)
    const envelope = await api('plugin/' + key + '/envelope')
    check(envelope.version === version && envelope.allowed.includes(op), '操作不符合当前状态，请重新收件。')
    const body = { action: op, version }
    if (op === 'accept') body.role_version = number(envelope.role_version)
    return stage({ op, id: key, body }, { op, envelope: mail(envelope) })
  }
  throw new HubError('不支持的操作。请使用 desk 提供的技能。')
}

// Plans come from the local preview, never from the model's confirmation arguments.
export async function commit(ctx, api, plan) {
  const { op, body } = plan
  if (op === 'avatar') {
    const { name, version } = await api('plugin/avatar', body, 'PUT')
    return { committed: op, name, version }
  }
  if (op === 'create' || op === 'update') {
    recheckPolicy(ctx, plan, body)
    const card =
      op === 'create' ? await api('agents', body) : await api('agents/' + id(plan.id), body, 'PUT')
    remember(ctx, card, plan.notes)
    return { committed: op, role: own(card) }
  }
  if (op === 'delegate') return { committed: op, letter: mail(await api('plugin/send', approvedMail(ctx, plan))) }
  const key = id(plan.id)
  if (op === 'reply') {
    approvedMail(ctx, plan)
    await recheckReply(api, plan)
  } else check(['accept', 'decline', 'done', 'cancel'].includes(op) && body.action === op, '操作无效。')
  const result = await api('plugin/' + key + (op === 'reply' ? '/reply' : '/decide'),
    op === 'reply' ? { ...body, role_version: number(plan.roleVersion), draft: id(plan.draft) } : body)
  return { committed: op, id: result.id, state: result.state }
}
