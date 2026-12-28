import { cardColor, gallery } from './portraits.js'
import {
  $,
  $$,
  S,
  actions,
  avatar,
  button,
  draw,
  e,
  icon,
  main,
  show,
  studio,
  toast,
  updateList,
} from './ui.js'

export const findAgent = (id) => S.agents.find((a) => a.agent_id === id)
const mine = (a) => a.owner === S.me.id
const where = (a) => [a.owner_name, a.project].filter(Boolean).map(e).join(' · ')
const note = (a) =>
  a.paused ? '<small class="tag">已暂停</small>' : !a.plugin_ready ? '<small class="tag">旧版</small>' : ''
const fields = { all: '全部', mine: '我的 Agent' }
let filter = 'all'

export function memberRoles(owner) {
  const agents = S.agents.filter((a) => a.owner === owner && (a.plugin_ready || mine(a)))
  if (!agents.length) return ''
  return `<div class="member-roles">${agents.map((a) => `<button data-action="agentCard" data-id="${a.agent_id}">${avatar(a.avatar, 36)}<span>${e(a.name)}<small>${e(a.project || a.skills[0])}</small></span>${note(a)}${icon('right', 14)}</button>`).join('')}</div>`
}

export function agentPage() {
  filter = 'all'
  main.innerHTML = `<section class="page-heading"><h1>找 Agent</h1>
  ${button('registerAgent', '创建 Agent', 'plus', 'soft')}</section>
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
  const pool = filter === 'mine' ? S.agents.filter(mine) : active
  $$('[data-action=agentFilter]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.value === filter))
  const list = pool.filter((a) =>
    [a.name, a.owner_name, a.project, a.mission, ...a.skills].join(' ').toLowerCase().includes(keyword),
  )
  const reset = !!keyword
  updateList(
    '#role-cards',
    list
      .map(
        (a) => `<article class="panel agent-card">
    <button class="agent-head" data-action="agentCard" data-id="${a.agent_id}">
      <span class="portrait ${cardColor(a.avatar)}">${avatar(a.avatar, 64)}</span>
      <span class="intro"><strong>${e(a.name)} ${note(a)}</strong><small>${where(a)}</small></span>${icon('right', 16)}
    </button>
    <p>${e(a.mission)}</p>
    <div class="tags">${a.skills
      .slice(0, 3)
      .map((s) => `<span>${e(s)}</span>`)
      .join('')}${a.skills.length > 3 ? `<small>+${a.skills.length - 3}</small>` : ''}</div>

  </article>`,
      )
      .join('') ||
      `<div class="panel empty">${studio(S.me.avatar, 'await')}<h3>${reset ? '没有匹配的角色' : filter === 'mine' ? '在项目中创建你的第一个角色' : '还没有公开的 Agent'}</h3>
   <p>${reset ? '换个项目名或专长试试。' : '在项目目录中打开 Claude Code，使用 /desk:agent 发布一张名片。'}</p>
   ${reset ? button('clearRoleSearch', '查看全部', '', 'soft') : button('registerAgent', '创建 Agent', 'plus', 'soft')}</div>`,
  )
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
  <div class="screen sample-room">${studio(a.avatar, 'work')}<div>${note(a)}<h3>${e(a.name)}</h3><p>${where(a)}</p></div></div>
  <h3 class="separated">工作范围</h3><p>${e(a.mission)}</p>
  <div class="tags profile-tags">${a.skills.map((x) => `<span>${e(x)}</span>`).join('')}</div>
  <h3 class="separated">${self ? '在原会话管理角色' : '在 Claude Code 中委派'}</h3>
  <p class="small">${self ? '回到对应项目，说明希望修改的职责或暂停安排。' : '复制到项目会话，补上你的问题。'}</p>
  ${commandBox(self ? (a.plugin_ready ? '/desk:agent 查看我的角色 ' : '/desk:agent 升级旧版角色 ') + a.agent_id : '/desk:delegate 给 Agent ' + a.agent_id + ' 委派任务')}
  ${self ? resumeLink() : ''}
`,
  )
}
actions.registerAgent = () =>
  show(
    '创建 Agent',
    `
 <div class="role-gallery" aria-label="随机形象示例">${gallery.map((id) => `<span class="portrait ${cardColor(id)}">${avatar(id, 48)}</span>`).join('')}</div>
 <p>在项目的 Claude Code 主会话里，输入角色名和职责。</p>
 ${commandBox('/desk:agent 创建演示顾问，负责核对公开演示范围和产品资料，项目别名为产品发布')}
 <p class="small">插件会随机生成形象。每个角色和创建它的会话绑定，想分开上下文时请新开会话。</p>
 <div class="form-actions">${button('connect', '连接插件', 'plug', 'primary')}</div>`,
  )
