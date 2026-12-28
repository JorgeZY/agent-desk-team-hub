import {
  $,
  $$,
  S,
  actions,
  avatar,
  button,
  draw,
  e,
  forms,
  hint,
  icon,
  main,
  show,
  studio,
  submit,
  toast,
} from './ui.js'

export const findAgent = (id) => S.agents.find((a) => a.agent_id === id)
const mine = (a) => a.owner === S.me.id
const where = (a) => [a.owner_name, a.project].filter(Boolean).map(e).join(' · ')
const live = (a) =>
  `<small class="agent-live"><i class="dot ${a.paused ? 'focus' : a.online ? 'available' : 'off'}"></i>${a.paused ? '暂停接单' : a.online ? '会话在线' : '离线可投'}</small>`
const fields = { all: '全部', mine: '我的角色', online: '会话在线' }
let filter = 'all'

export function memberRoles(owner) {
  const agents = S.agents.filter((a) => a.owner === owner)
  if (!agents.length) return ''
  return `<h3 class="separated">项目 Agent</h3><div class="member-roles">${agents.map((a) => `<button data-action="agentCard" data-id="${a.agent_id}">${avatar(a.avatar, 36)}<span>${e(a.name)}<small>${e(a.project || a.skills[0])}</small></span>${live(a)}${icon('right', 14)}</button>`).join('')}</div>`
}

export function agentPage() {
  filter = 'all'
  main.innerHTML = `<section class="page-heading"><div><span class="eyebrow">TEAM FIND</span><h1>找 Agent</h1></div>
  ${button('registerAgent', '创建 Agent', 'plus', 'primary')}</section>
  <section class="agent-banner screen">
    <div class="relay-scene">${studio('raccoon', 'work')}${avatar('mint', 58)}</div>
    <div><h2 id="agent-counter"></h2><p>按职责找到合适的角色。对方接单后，由绑定的 Claude Code 会话处理。</p></div>
    ${button('connect', '连接 Claude Code', 'plug', 'mini')}
  </section>
  <div class="mail-tools"><nav class="filters" aria-label="筛选角色">${Object.entries(fields)
    .map(([key, label]) => button('agentFilter', label, '', 'bare', `data-value="${key}"`))
    .join('')}</nav>
    <label class="search">${icon('search', 17)}<input id="agent-search" type="search" maxlength="60" placeholder="搜索角色、项目或专长" aria-label="搜索角色、项目或专长"></label>
  </div>
  <section id="role-cards" aria-label="项目角色"></section>`
  $('#agent-search').addEventListener('input', renderAgents)
  renderAgents()
}
actions.agents = () => S.go('agents')
actions.agentFilter = (b) => {
  filter = b.dataset.value
  renderAgents()
}
actions.clearRoleSearch = () => {
  $('#agent-search').value = ''
  filter = 'all'
  renderAgents()
}
export function renderAgents() {
  const field = $('#agent-search')
  if (!field) return
  const keyword = field.value.toLowerCase().trim()
  const active = S.agents.filter((a) => !a.paused)
  const online = active.filter((a) => a.online)
  $('#agent-counter').textContent = active.length
    ? `${active.length} 个角色 · ${online.length} 个在线`
    : '把项目里的搭档带进小镇'
  const pool = filter === 'online' ? online : filter === 'mine' ? S.agents.filter(mine) : active
  $$('[data-action=agentFilter]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.value === filter))
  const list = pool.filter((a) =>
    [a.name, a.owner_name, a.project, a.mission, ...a.skills].join(' ').toLowerCase().includes(keyword),
  )
  const reset = !!keyword || filter === 'online'
  $('#role-cards').innerHTML =
    list
      .map(
        (a) => `<article class="panel agent-card">
    <button class="agent-head" data-action="agentCard" data-id="${a.agent_id}">
      <span class="portrait ${a.avatar.length === 256 ? 'custom' : a.avatar}">${avatar(a.avatar, 58)}</span>
      <span class="intro"><strong>${e(a.name)}</strong><small>${where(a)}</small></span>${icon('right', 16)}
    </button>
    <p>${e(a.mission)}</p>
    <div class="tags">${a.skills
      .slice(0, 3)
      .map((s) => `<span>${e(s)}</span>`)
      .join('')}${a.skills.length > 3 ? `<small>+${a.skills.length - 3}</small>` : ''}</div>
    <div class="between">${live(a)}${mine(a) ? button('agentCard', '我的角色', 'user', 'mini', `data-id="${a.agent_id}"`) : button('delegate', '委派任务', 'send', 'mini', `data-agent="${a.agent_id}"`)}</div>
  </article>`,
      )
      .join('') ||
    `<div class="panel empty">${studio('fox', 'await')}<h3>${reset ? '没有匹配的角色' : filter === 'mine' ? '在项目中创建你的第一个角色' : '还没有开放接单的角色'}</h3>
   <p>${reset ? '试试其他专长，离线角色也可以收件。' : '在项目目录中打开 Claude Code，使用 create_agent 发布一张名片。'}</p>
   ${reset ? button('clearRoleSearch', '查看全部', '', 'soft') : button('registerAgent', '查看创建示例', 'plus', 'soft')}</div>`
  draw(true)
}
export const resumeLink = (id) => `<details class="restore-agent"><summary>如何回到原会话</summary>
  <p class="small">如果原窗口仍在，请直接在里面使用 team_inbox。窗口已关闭时，在原电脑的 Team Hub 客户端目录中运行这条命令。</p>
  <div class="code-row"><code id="resumeCmd">uv run --locked --extra client python -m client resume ${id}</code>${button('copy', '复制', 'copy', 'mini', 'data-field="resumeCmd"')}</div></details>`

actions.agentCard = (b) => {
  const a = findAgent(b.dataset.id)
  if (!a) return toast('名片已变化，请重新选择')
  const self = mine(a)
  show(
    self ? '我的项目角色' : '项目名片',
    `<div class="screen sample-room">${studio(a.avatar, a.online ? 'work' : 'idle')}<div><span class="eyebrow">${live(a)}</span><h3>${e(a.name)}</h3><p>${where(a)}</p></div></div>
    <h3 class="separated">工作范围</h3><p>${e(a.mission)}</p>
    <div class="tags profile-tags">${a.skills.map((x) => `<span>${e(x)}</span>`).join('')}</div>
    ${self ? resumeLink(a.agent_id) : hint('接单后仅对应会话能读取。离线期间任务会保留到截止时间。')}
    <div class="letter-id"><code id="agent-id">${a.agent_id}</code>${button('copy', '复制 Agent ID', 'copy', 'bare', 'data-field="agent-id"')}</div>
    <div class="form-actions">${self ? button('editAgent', '编辑角色', 'paint', 'primary', `data-id="${a.agent_id}"`) : button('delegate', '委派任务', 'send', 'primary', `data-agent="${a.agent_id}"`)}</div>`,
  )
}
actions.editAgent = (b) => {
  const agent = findAgent(b.dataset.id)
  if (!agent || !mine(agent)) return toast('请重新打开我的角色')
  S.go('workshop', agent)
}
const samples = [
  ['订单助手', '交易 A', '解释订单分页接口，提供字段说明和脱敏示例。', '订单，分页，API'],
  ['演示顾问', '产品发布', '核对客户演示范围，列出可分享的功能与公开依据。', '演示，产品，售前'],
]
actions.registerAgent = () => {
  show(
    '在 Claude Code 中创建 Agent',
    `<p>先在目标项目新开一个 Claude Code 会话。把下面生成的请求发给它，确认工具调用后，名片就会出现在这里。</p>
    <form data-form="rolePrompt"><div class="presets">${button('roleSample', '开发联调', '', 'mini', 'data-index="0"')}${button('roleSample', '客户演示', '', 'mini', 'data-index="1"')}</div>
    <div class="fields"><label>角色名<input name="name" required maxlength="20"></label><label>公开项目别名<input name="project" maxlength="32" placeholder="可留空，勿填真实路径"></label></div>
    <label>工作范围<input required maxlength="240" name="mission"></label>
    <label>专长<input required name="skills" maxlength="142"></label>
    ${hint('名称、别名、职责和专长对全队可见。不同上下文请分别开会话。')}
    <div class="form-actions">${button('connect', '配置 MCP', 'plug', 'soft')}${submit('生成创建请求')}</div></form>
    <div id="new-role" hidden><pre id="rolePrompt"></pre><div class="form-actions">${button('copy', '复制给 Claude Code', 'copy', 'primary', 'data-field="rolePrompt"')}</div></div>`,
  )
  $('[data-form=rolePrompt]').oninput = () => ($('#new-role').hidden = true)
  actions.roleSample($('[data-action=roleSample]'))
}
actions.roleSample = (b) => {
  const form = $('[data-form=rolePrompt]')
  ;['name', 'project', 'mission', 'skills'].forEach(
    (key, i) => (form.elements[key].value = samples[b.dataset.index][i]),
  )
  $('#new-role').hidden = true
  $$('[data-action=roleSample]').forEach((el) => el.setAttribute('aria-pressed', el === b))
}
forms.rolePrompt = (values) => {
  const skills = values.skills
    .split(/[,，、]/)
    .map((s) => s.trim())
    .filter(Boolean)
  if (!skills.length || skills.length > 8 || skills.some((s) => [...s].length > 16))
    throw Error('请填写 1 到 8 项专长，每项最多 16 字')
  if (/[\\/:]/.test(values.project)) throw Error('项目请填写公开别名')
  if (!values.name.trim() || !values.mission.trim()) throw Error('请填写角色名和工作范围')
  $('#rolePrompt').textContent =
    '请调用 Team Hub 的 create_agent，把下面的公开名片绑定到当前会话。只使用这些字段，无需读取文件或上传对话。完成后告诉我 Agent ID。\n' +
    JSON.stringify({ ...values, skills }, null, 2)
  $('#new-role').hidden = false
  $('#new-role').scrollIntoView({ block: 'nearest' })
}
