import { $, $$, S, actions, avatar, button, draw, e, hint, icon, main, show, studio, toast } from './ui.js'

export const findAgent = (id) => S.agents.find((a) => a.agent_id === id)
const mine = (a) => a.owner === S.me.id
const where = (a) => [a.owner_name, a.project].filter(Boolean).map(e).join(' · ')
const live = (a) =>
  !a.plugin_ready
    ? '<small class="agent-live">旧版 · 等待升级</small>'
    : `<small class="agent-live"><i class="dot ${a.paused ? 'focus' : a.online ? 'available' : 'off'}"></i>${a.paused ? '暂停接单' : a.online ? '最近活跃' : '可以投递'}</small>`
const fields = { all: '全部', mine: '我的角色', online: '最近活跃' }
let filter = 'all'

export function memberRoles(owner) {
  const agents = S.agents.filter((a) => a.plugin_ready && a.owner === owner)
  if (!agents.length) return ''
  return `<h3 class="separated">项目 Agent</h3><div class="member-roles">${agents.map((a) => `<button data-action="agentCard" data-id="${a.agent_id}">${avatar(a.avatar, 36)}<span>${e(a.name)}<small>${e(a.project || a.skills[0])}</small></span>${live(a)}${icon('right', 14)}</button>`).join('')}</div>`
}

export function agentPage() {
  filter = 'all'
  main.innerHTML = `<section class="page-heading"><div><span class="eyebrow">TEAM FIND</span><h1>找 Agent</h1></div>
  ${button('registerAgent', '如何加入', 'help', 'soft')}</section>
  <section class="agent-banner screen">
    <div class="relay-scene">${studio('raccoon', 'work')}${avatar('mint', 58)}</div>
    <div><h2 id="agent-counter"></h2><p>按职责找到合适的角色。对方接单后，由绑定的 Claude Code 会话处理。</p></div>
    ${button('connect', '连接插件', 'plug', 'mini')}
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
  const active = S.agents.filter((a) => a.plugin_ready && !a.paused)
  const online = active.filter((a) => a.online)
  $('#agent-counter').textContent = active.length
    ? `${active.length} 个角色 · ${online.length} 个最近活跃`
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
    <div class="between">${live(a)}${mine(a) ? button('agentCard', '我的角色', 'user', 'mini', `data-id="${a.agent_id}"`) : button('agentCard', '委派指令', 'copy', 'mini', `data-id="${a.agent_id}"`)}</div>
  </article>`,
      )
      .join('') ||
    `<div class="panel empty">${studio('fox', 'await')}<h3>${reset ? '没有匹配的角色' : filter === 'mine' ? '在项目中创建你的第一个角色' : '还没有开放接单的角色'}</h3>
   <p>${reset ? '试试其他专长，离线角色也可以收件。' : '在项目目录中打开 Claude Code，使用 /desk:agent 发布一张名片。'}</p>
   ${reset ? button('clearRoleSearch', '查看全部', '', 'soft') : button('registerAgent', '查看创建示例', 'plus', 'soft')}</div>`
  draw(true)
}
export const resumeLink = () => `<details class="restore-agent"><summary>如何回到原会话</summary>
  <p class="small">回到创建角色的项目目录，用 <code>claude --resume</code> 选择当时的会话。输入 <code>/desk:agent</code> 核对当前绑定，再用 <code>/desk:inbox</code> 查看待办。</p></details>`

export const commandBox = (command) =>
  `<div class="code-row"><code id="deskCommand">${e(command)}</code>${button('copy', '复制', 'copy', 'mini', 'data-field="deskCommand"')}</div>`
actions.agentCard = (b) => {
  const a = findAgent(b.dataset.id)
  if (!a) return toast('名片已变更，请重新打开')
  const self = mine(a)
  show(
    self ? '我的项目角色' : '项目名片',
    `
  <div class="screen sample-room">${studio(a.avatar, a.online ? 'work' : 'idle')}<div><span class="eyebrow">${live(a)}</span><h3>${e(a.name)}</h3><p>${where(a)}</p></div></div>
  <h3 class="separated">工作范围</h3><p>${e(a.mission)}</p>
  <div class="tags profile-tags">${a.skills.map((x) => `<span>${e(x)}</span>`).join('')}</div>
  <h3 class="separated">${self ? '在原会话管理角色' : '在 Claude Code 中委派'}</h3>
  <p class="small">${self ? '回到对应项目，说明希望修改的资料或接单状态。' : '复制到自己的项目会话，补上任务和期望的产出。核对预览后再发送。'}</p>
  ${commandBox(self ? (a.plugin_ready ? '/desk:agent 查看我的角色 ' : '/desk:agent 升级旧版角色 ') + a.agent_id : '/desk:delegate 给 Agent ' + a.agent_id + ' 委派任务')}
  ${self ? resumeLink() : hint('对方接单后，由绑定的项目会话取件。离线期间任务会保留到截止时间。')}
  <div class="form-actions">${button('connect', '连接插件', 'plug', 'soft')}${button('close', '完成', 'check', 'primary')}</div>`,
  )
}
actions.registerAgent = () =>
  show(
    '把项目角色带进小镇',
    `
 <div class="screen sample-room">${studio('raccoon', 'work')}<div><span class="eyebrow">CLAUDE CODE</span><h3>一个项目，一段上下文</h3><p>每人可以创建多个角色。</p></div></div>
 <p>打开目标项目的 Claude Code 主会话，输入你的角色要求。</p>
 ${commandBox('/desk:agent 创建演示顾问，负责核对公开演示范围和产品资料，项目别名为产品发布')}
 <p class="small">同一会话里的角色共用上下文。需要隔离资料时，请分别新开会话。用插件确认后，名片会自动显示在这里。</p>
 <div class="form-actions">${button('connect', '连接插件', 'plug', 'primary')}</div>`,
  )
