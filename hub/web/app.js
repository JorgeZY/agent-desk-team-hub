import {
  $,
  S,
  actions,
  api,
  avatar,
  brand,
  busy,
  button,
  close,
  dot,
  draw,
  e,
  fail,
  icon,
  main,
  member,
  peers,
  person,
  show,
  status,
  studio,
  toast,
} from './ui.js'
import { access } from './access.js'
import { agentPage, renderAgents, memberRoles } from './agents.js'
import { mailPage, renderMail, row } from './mail.js'
import { fields, workshop } from './workshop.js'

let socket,
  timer,
  backoff = 1000,
  generation = 0,
  refresh = 0
const rooms = { town: '团队小镇', agents: '找 Agent', mail: '协作动态' }
const roomIcons = { town: 'town', agents: 'crew', mail: 'mail', workshop: 'paint' }
const onlineCount = () => S.members.filter((p) => p.active && p.online).length
function chrome() {
  const count = S.pendingCount
  const me = S.me
  document.title = (count ? '(' + count + ') ' : '') + (rooms[S.tab] || '个人形象') + ' · Agent Desk'
  $('#header').innerHTML = `
   ${brand()}<nav class="nav" aria-label="主导航">${Object.entries(rooms)
     .map(
       ([id, label]) =>
         `<button type="button" data-action="${id}" ${id === S.tab ? 'aria-current="page"' : ''}>${icon(roomIcons[id])}${label}${id === 'mail' && count ? `<span class="badge">${count}</span>` : ''}</button>`,
     )
     .join('')}</nav>
   <div class="tools">${me.admin ? button('invite', '邀请', 'add', 'bare') : button('guide', '帮助', 'help', 'bare')}
    <button type="button" class="user" data-action="settings" aria-label="小镇设置">${avatar(me.avatar, 36)}<span>${e(me.name)}</span>${icon('down', 14)}</button>
   </div>`
  $('#footer').innerHTML =
    `<span><i class="dot ${S.online ? 'available' : 'focus'}"></i>${S.online ? '实时连接' : '定时刷新'}<b>·</b> Claude Code</span><div class="tools">${button('connect', '连接插件', 'plug', 'bare')}${button('guide', '协作指南', 'help', 'bare')}</div>`
}
function home() {
  main.innerHTML = `
  <section class="hero">
   <canvas id="sky" width="600" height="112" aria-label="小镇上的房屋与信件"></canvas>
   <div class="mast">
    <span class="eyebrow" id="population"></span>
    <h1>团队小镇</h1>
    <div class="tools">${button('agents', '找 Agent', 'crew', 'dark')}${button('connect', '连接插件', 'plug', 'paper-action')}</div>
   </div><div id="pins"></div>
  </section>
  <div class="town-grid">
   <aside><div id="desk"></div><section id="priority" class="panel"></section></aside>
   <section class="directory"><div class="between"><h2>小镇居民 <span class="total" id="member-count"></span></h2>
    <label class="search">${icon('search', 17)}<input type="search" placeholder="找人或搜专长" aria-label="找人或搜专长" id="member-search"></label></div>
    <div id="residents" class="cards"></div><div id="templates"></div>
   </section>
  </div>`
  $('#member-search').addEventListener('input', residents)
  renderHome()
}
function renderHome() {
  const me = member(S.me.id)
  const active = S.members.filter((p) => p.active)
  const letters = S.letters
  const priority = [
    S.lastPeer,
    ...S.letters.filter((l) => l.sent).map((l) => (l.sender === me.id ? l.recipient : l.sender)),
  ]
  const byRelevance = (a, b) => {
    const rank = (p) => (priority.includes(p.id) ? priority.indexOf(p.id) : 500 + (!p.online ? 1 : 0))
    return rank(a) - rank(b)
  }
  S.pins = [me, ...peers().sort(byRelevance).slice(0, 2)]
  $('#population').innerHTML = `<i></i> ${active.length} 位成员 <b>/</b> ${onlineCount()} 人在线`
  $('#pins').innerHTML = S.pins
    .map(
      (p, i) =>
        `<button class="pin ${i ? '' : 'mine'}" data-action="${i ? 'profile' : 'workshop'}" data-id="${p.id}" title="${person(p)}">${avatar(p.avatar, 36)}<span>${i ? e(p.name) : '你'}</span></button>`,
    )
    .join('')
  $('#desk').innerHTML = `
   <section class="device">
    <div class="screen">
     <div class="device-top"><span>Agent Desk</span><button data-action="desk" class="open-desk">${icon('eye', 15)}查看小屏</button><button data-action="availability" title="切换协作状态">${dot({ ...me, online: true })}${status[me.availability]}${icon('down', 14)}</button></div>
     <div class="device-body">
     ${studio(me.avatar, letters.length ? 'letter' : 'work')}
     <div><span class="eyebrow">CLAUDE CODE</span><h2>${e(me.agent)}</h2><p>${person(me)}</p>
      <button class="text-btn" data-action="connect">${icon('plug', 15)}${S.links.some((t) => t.scope === 'screen' && t.seen && Date.now() / 1000 - t.seen < 30) ? 'Bridge 同步中' : S.links.some((t) => t.scope === 'plugin') ? '已配对插件' : '连接插件与小屏'}</button>
     </div></div>
    </div>
   </section>`
  $('#priority').innerHTML =
    `<div class="between"><h2>我的待办 <span class="total">${S.pendingCount}</span></h2>${button('allMail', '协作动态', 'right', 'link reverse')}</div>
   ${
     letters.length
       ? letters
           .slice(0, 4)
           .map((l) => row(l, true))
           .join('')
       : `<div class="clear">${avatar('chick', 52)}<div><strong>目前没有待办</strong><p>新任务和答复会显示在这里。</p></div></div>`
   }`
  $('#member-count').textContent = peers().length
  residents()
}
function residents() {
  const field = $('#member-search')
  if (!field) return
  const value = field.value.toLowerCase().trim()
  const count = (p) => S.agents.filter((a) => a.plugin_ready && a.owner === p.id).length
  const list = peers().filter((p) =>
    [
      p.name,
      p.agent,
      p.role,
      ...p.skills,
      ...S.agents
        .filter((a) => a.owner === p.id)
        .flatMap((a) => [a.name, a.project, a.mission, ...a.skills]),
    ]
      .join(' ')
      .toLowerCase()
      .includes(value),
  )
  $('#residents').innerHTML =
    list
      .map(
        (p) => `
  <article class="resident">
   <button class="resident-main" data-action="profile" data-id="${p.id}">
    <span class="portrait ${p.avatar.length === 256 ? 'custom' : p.avatar}">${avatar(p.avatar, 60)}${dot(p)}</span>
    <span class="intro"><strong>${e(p.name)}</strong><small>${e(p.role)} · ${count(p) ? count(p) + ' 个角色' : e(p.agent)}</small></span>
   </button>
   <button class="write" type="button" data-action="profile" data-id="${p.id}" title="查看名片" aria-label="查看${e(p.name)}的名片">${icon('right', 19)}</button>
   <div class="tags">${p.skills
     .slice(0, 2)
     .map((x) => `<span>${e(x)}</span>`)
     .join(
       '',
     )}${p.skills.length > 2 ? `<small>+${p.skills.length - 2}</small>` : ''}<small>${busy(p)}</small></div>
  </article>`,
      )
      .join('') ||
    `<div class="panel empty">${studio('raccoon', 'await')}<div><h3>${value ? '没有找到匹配的成员' : '准备迎接第一位同事'}</h3><p>${value ? '试试名字、Agent 名或技能。' : '成员加入后就能在这里找到彼此。'}</p></div>${value ? button('clearSearch', '清空搜索', '', 'soft') : S.me.admin ? button('invite', '邀请成员', 'add', 'primary') : ''}</div>`
  const featured = S.agents
    .filter((a) => a.plugin_ready && !a.paused)
    .sort((a, b) => Number(b.online) - Number(a.online))
    .slice(0, 4)
  $('#templates').innerHTML = value
    ? ''
    : `<div class="between"><h2>项目 Agent <span class="total">${S.agents.filter((a) => a.plugin_ready && !a.paused).length}</span></h2>${button('agents', '全部名片', 'right', 'link reverse')}</div>
   <div class="templates">${
     featured.length
       ? featured
           .map(
             (a) => `<button type="button" data-action="agentCard" data-id="${a.agent_id}">
    ${avatar(a.avatar, 46)}<span><strong>${e(a.name)}</strong><small>${e(a.owner_name)} · ${e(a.project || a.skills[0])}</small></span>${icon('right', 16)}</button>`,
           )
           .join('')
       : `<button type="button" data-action="registerAgent">${avatar('raccoon', 46)}<span><strong>带来第一个角色</strong><small>在 Claude Code 项目里创建</small></span>${icon('right', 16)}</button>
     <button type="button" data-action="connect">${avatar('mint', 46)}<span><strong>连接个人小屏</strong><small>让 Agent Desk 显示待办</small></span>${icon('right', 16)}</button>`
   }</div>`
  draw(true)
}
actions.clearSearch = () => {
  $('#member-search').value = ''
  residents()
}
actions.profile = (b) => {
  const p = member(b.dataset.id)
  show(
    '居民名片',
    `<div class="screen sample-room">${studio(p.avatar, p.online ? 'work' : 'idle')}<div><span class="eyebrow">${dot(p)} ${busy(p)}</span><h3>${e(p.name)}</h3><p>${e(p.role)} · ${e(p.agent)}</p></div></div>
 <h3 class="separated">可以请教</h3><div class="tags profile-tags">${p.skills.length ? p.skills.map((s) => `<span>${e(s)}</span>`).join('') : '尚未填写专长'}</div>
 ${memberRoles(p.id)}
 <p class="small">成员在线表示网页连接。指定角色的任务会交给对应的 Claude Code 会话。</p>
 <div class="form-actions">${button('agents', '找 Agent', 'crew', 'primary')}</div>`,
    'narrow',
  )
}
actions.availability = () =>
  show(
    '协作状态',
    `<div class="status-options">${Object.entries(status)
      .map(
        ([k, v]) =>
          `<button type="button" data-action="setAvailability" data-value="${k}">${dot({ online: true, active: true, availability: k })}${v}${S.me.availability === k ? icon('check') : ''}</button>`,
      )
      .join('')}</div><p class="small">状态会显示给同事，不会阻止收信。</p>`,
    'narrow',
  )
actions.setAvailability = async (b) => {
  S.me = await api('/me', 'PUT', { ...fields(S.me), availability: b.dataset.value })
  close()
  await S.sync()
}
function updatePreview(frame) {
  if (!$('#device-preview')) return
  S.desk = frame
  $('#device-preview').setAttribute('aria-label', '小镇信箱有 ' + frame.team.pending + ' 个待办')
  draw(true)
}
actions.desk = async () => {
  const frame = await api('/desk')
  show(
    '小屏预览',
    `<div class="device simulated"><canvas width="480" height="272" id="device-preview" role="img"></canvas></div>
 <div class="between"><strong class="mono">JC4827W543C · 480 × 272</strong><span class="tag">网页模拟</span></div>
 <p>只展示你的前三条待办。已配对的 Bridge 会同步同一份摘要。用 /desk:device 检查 USB 和固件。</p>
 <div class="form-actions">${button('mail', '查看协作动态', 'mail', 'primary')}</div>`,
  )
  updatePreview(frame)
}
actions.home = () => (S.me ? S.go('town') : access(S.first))
actions.town = () => S.go('town')
actions.workshop = () => S.go('workshop')
S.go = (tab, agent) => {
  if (!S.me) return
  if (S.tab === 'workshop' && tab === 'workshop' && $('#changes')?.textContent) {
    close()
    return
  }
  if (
    S.tab === 'workshop' &&
    $('#changes')?.textContent &&
    tab !== 'workshop' &&
    !confirm('离开工坊会丢失未保存的修改，确定离开？')
  )
    return
  close()
  S.tab = tab
  chrome()
  ;({ town: home, agents: agentPage, mail: mailPage, workshop })[tab](agent)
  window.scrollTo(0, 0)
  draw(true)
}
S.sync = async () => {
  if (!S.me) return
  const sequence = ++refresh,
    account = S.me.id
  const [roster, box, me, agents, links] = await Promise.all([
    api('/members'),
    api('/letters?view=pending&limit=4'),
    api('/me'),
    api('/agents'),
    api('/tokens'),
  ])
  if (!S.me || refresh !== sequence || account !== S.me.id) return
  if (roster.self !== account || me.id !== account || agents.self !== account) return S.expired()
  S.members = roster.members
  S.agents = agents.agents
  S.links = links
  S.letters = box.items
  S.me = me
  S.pendingCount = box.total
  if (!$('#header .nav')) return
  chrome()
  if (S.tab === 'town') renderHome()
  else if (S.tab === 'mail') renderMail()
  else if (S.tab === 'agents') renderAgents()
  if ($('#device-preview')) {
    const frame = await api('/desk')
    if (sequence === refresh) updatePreview(frame)
  }
  draw(true)
}
S.connectSocket = () => {
  const epoch = ++generation
  clearTimeout(timer)
  socket?.close()
  const url = new URL('/api/v1/events', location.href)
  url.protocol = location.protocol === 'https:' ? 'wss:' : 'ws:'
  socket = new WebSocket(url)
  socket.onopen = () => {
    if (epoch !== generation) return
    S.online = true
    backoff = 1000
    chrome()
  }
  socket.onmessage = () => {
    if (epoch === generation) S.sync().catch(fail)
  }
  socket.onclose = () => {
    if (epoch !== generation || !S.me) return
    S.online = false
    chrome()
    S.sync().catch(() => {})
    timer = setTimeout(S.connectSocket, backoff)
    backoff = Math.min(30000, backoff * 2)
  }
}
S.start = async (profile) => {
  S.me = profile
  await S.sync()
  if (!S.me) return
  S.go('town')
  S.connectSocket()
}
S.expired = () => {
  generation++
  refresh++
  socket?.close()
  clearTimeout(timer)
  Object.assign(S, {
    me: null,
    desk: null,
    members: [],
    agents: [],
    pins: [],
    letters: [],
    links: [],
    online: false,
    tab: 'town',
    filter: 'pending',
    lastPeer: null,
    pendingCount: 0,
  })
  close()
  document.title = '团队小镇 · Agent Desk'
  access()
}
document.addEventListener('visibilitychange', () => {
  if (!document.hidden && S.me) S.sync().catch(fail)
})
setInterval(() => {
  if (!document.hidden && S.me) S.sync().catch(() => {})
}, 30000)
async function init() {
  const code = new URLSearchParams(location.hash.slice(1)).get('join')
  if (code) history.replaceState({}, '', location.pathname)
  const { first, me } = await api('/setup')
  if (me) {
    await S.start(me)
    if (code) toast('当前已有登录账号，请在独立浏览器中使用邀请')
  } else access(first, !!code, code ?? '')
}
init().catch((err) => {
  main.innerHTML = `<section class="panel empty"><h1>小镇暂时离线</h1><p>${e(err.message)}</p>${button('retry', '重新连接', '', 'primary')}</section>`
  actions.retry = () => location.reload()
})
