import { check, DeskError, nonce, notesFor, preview, remember } from './local.mjs'
import { personal } from './link.mjs'
import { portrait, randomPortrait } from './portrait.mjs'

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
function publicData(ctx, body) {
  const v = JSON.stringify(body).toLowerCase()
  const project = JSON.stringify(ctx.project).slice(1, -1).toLowerCase()
  check(
    !v.includes(ctx.session) &&
      !v.includes(ctx.tag) &&
      !v.includes(ctx.proof) &&
      !(project.length > 2 && v.includes(project)) &&
      !/\b(?:plug_|screen_|desk_|web_|setup_|join_)[\w-]{18,}/i.test(v),
    '已拦截可能包含本机路径、凭据或会话标识的内容，请脱敏后重试。',
  )
  return body
}
function role(data) {
  const skill = data.skills
  check(Array.isArray(skill) && skill.length && skill.length <= 8, '请提供 1 至 8 项专长。')
  const project = string(data.project, 32, true)
  check(!/[\/\\:]/.test(project), '只使用简短公开别名，不要填写项目路径。')
  const avatar = data.avatar ?? null
  check(
    avatar === null ||
      (typeof avatar === 'string' &&
        /^(fox|raccoon|chick|snow|panda|mint|[0-9a-f]{256})$/.test(avatar) &&
        !/^[0]+$/.test(avatar)),
    '可留空随机生成，或提供符合规范的 16×16 像素编码。',
  )
  return {
    name: string(data.name, 20),
    mission: string(data.mission, 240),
    project,
    skills: [...new Set(skill.map((x) => string(x, 16)))],
    avatar,
  }
}
function other(card) {
  const { agent_id, owner_name, name, mission, skills, project, version } = card
  return { agent_id, owner_name, name, mission, skills, project, version }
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

export async function propose(ctx, config, api, input) {
  const { op } = input
  const stage = (plan, description) => preview(ctx, config, plan, description)
  if (op === 'device') return personal()
  if (op === 'avatar') {
    const { pixels, preview } = portrait(input)
    const me = await api('me')
    const body = publicData(ctx, { avatar: pixels, version: number(me.version) })
    return stage({ op, body }, { op, name: me.name, pixels: input.pixels, preview })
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
    publicData(ctx, body)
    const notes =
      input.instructions === undefined ? undefined : string(input.instructions, 1800, true, true)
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
    const body = publicData(ctx, {
      agent_id: key,
      agent_version: card.version,
      ...(visitor ? { from_agent_id: visitor.agent_id, from_agent_version: visitor.version } : {}),
      topic: string(input.topic, 60),
      question: string(input.question, 2000, false, true),
      ttl: number(input.ttl ?? 24, 168),
      client_id: nonce(16),
    })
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
    return api('plugin/inbox?offset=' + offset + '&view=' + view)
  }
  if (op === 'status') {
    return api('plugin/' + id(input.letter_id) + '/envelope')
  }
  if (op === 'read') {
    const key = id(input.letter_id)
    const item = await api('letters/' + key + '/read', {})
    return {
      letter: item,
      local_instructions: item.recipient === config.member ? notesFor(ctx, item.agent_id) : '',
    }
  }
  if (op === 'reply') {
    const key = id(input.letter_id)
    const letter = await api('letters/' + key)
    check(
      letter.by_plugin &&
        letter.recipient === config.member &&
        letter.state === 'accepted' &&
        letter.picked_at &&
        letter.version === number(input.version),
      '请先在原会话打开已确认的问题并核对版本。',
    )
    const body = publicData(ctx, {
      version: letter.version,
      draft_version: 0,
      answer: string(input.answer, 4000, false, true),
      source: string(input.source, 300, true, true),
    })
    return stage(
      { op, id: key, body },
      {
        op,
        letter_id: key,
        to: letter.sender,
        topic: letter.topic,
        as: letter.agent_name,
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
    return stage({ op, id: key, body: { action: op, version } }, { op, envelope })
  }
  throw new DeskError('不支持的操作。请使用 desk 提供的技能。')
}

// Plans come from the local preview, never from the model's confirmation arguments.
export async function commit(ctx, api, plan) {
  const { op, body } = plan
  if (op === 'avatar') {
    const { name, version } = await api('plugin/avatar', body, 'PUT')
    return { committed: op, name, version }
  }
  if (op === 'create' || op === 'update') {
    const card =
      op === 'create' ? await api('agents', body) : await api('agents/' + id(plan.id), body, 'PUT')
    remember(ctx, card, plan.notes)
    return { committed: op, role: own(card) }
  }
  if (op === 'delegate') return { committed: op, letter: await api('plugin/send', body) }
  const key = id(plan.id)
  if (op === 'reply') return { committed: op, ...(await api('plugin/' + key + '/reply', body)) }
  check(['accept', 'decline', 'done', 'cancel'].includes(op) && body.action === op, '操作无效。')
  return { committed: op, ...(await api('plugin/' + key + '/decide', body)) }
}
