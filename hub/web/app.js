import { $, S, actions, api, avatar, brand, button, close, draw, e, fail, icon, main, toast } from './ui.js'
import { access } from './access.js'
import { refreshSecurity } from './security.js'
import { agentPage, renderAgents } from './agents.js'
import { mailPage, renderMail } from './mail.js'
import { activity, receiveAlerts, resetAlerts } from './alerts.js'
import { workshop, refreshPortrait } from './workshop.js'
import { enterTown, refreshTown, leaveTown } from './town.js'

let socket,
  timer,
  backoff = 1000,
  generation = 0,
  refresh = 0
const rooms = { town: '小镇', agents: '找 Agent', mail: '问答' }
const roomIcons = { town: 'town', agents: 'crew', mail: 'mail', workshop: 'paint' }
const headerKey = () => [S.me?.id, S.me?.version, S.tab, S.pendingCount].join('/')
function chrome() {
  S.header = headerKey()
  const count = S.pendingCount
  const me = S.me
  document.title = (count ? '(' + count + ') ' : '') + (rooms[S.tab] || '个人形象') + ' · TeamHub'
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
    !confirm('个人形象还没保存，确定离开？')
  )
    return
  if (S.tab === 'town') leaveTown()
  if (S.tab === 'workshop') S.paintPortrait = null
  close()
  S.tab = tab
  document.body.classList.toggle('playing-town', tab === 'town')
  chrome()
  ;({ town: enterTown, agents: agentPage, mail: mailPage, workshop })[tab](agent)
  window.scrollTo(0, 0)
  draw(true)
}
S.sync = async () => {
  if (!S.me) return
  const sequence = ++refresh,
    account = S.me.id
  const [roster, box, me, agents] = await Promise.all([
    api('/members'),
    activity(),
    api('/me'),
    api('/agents'),
  ])
  if (!S.me || refresh !== sequence || account !== S.me.id) return
  if (roster.self !== account || me.id !== account || agents.self !== account || box.self !== account)
    return S.expired()
  S.members = roster.members
  S.agents = agents.agents
  const changed = S.me.mode_epoch !== me.mode_epoch || S.me.mode_forced !== me.mode_forced
  S.me = me
  const card = $('#modal [data-card-version]')?.dataset
  if ($('#modal .mode-panel, #modal .mode-members')) {
    await refreshSecurity()
    if (sequence !== refresh || account !== S.me?.id) return
  } else if (card && !S.agents.some((a) => a.agent_id === card.cardId && a.version === +card.cardVersion)) {
    close()
    toast('角色或接收模式已变更，请重新核对名片。')
  } else if (changed && !$('#modal [data-action="saveMode"]:disabled') &&
    $('#modal [data-action="security"], #modal [data-progress], #modal [data-form="approveReview"], #modal #deskCommand, #modal .guide')) {
    close()
    toast('协作模式已更新，请在「安全与隐私」查看当前设置。')
  }
  S.pendingCount = box.total
  receiveAlerts(box)
  if (!$('#header .nav')) return
  if (S.header !== headerKey()) chrome()
  if (S.tab === 'town') refreshTown()
  else if (S.tab === 'mail') renderMail()
  else if (S.tab === 'agents') renderAgents()
  else if (S.tab === 'workshop') refreshPortrait()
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
    backoff = 1000
  }
  socket.onmessage = () => {
    if (epoch === generation) S.sync().catch(fail)
  }
  socket.onclose = () => {
    if (epoch !== generation || !S.me) return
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
  resetAlerts()
  leaveTown()
  document.body.classList.remove('playing-town')
  Object.assign(S, {
    me: null,
    members: [],
    agents: [],
    tab: 'town',
    filter: 'pending',
    pendingCount: 0,
    header: '',
  })
  close()
  document.title = 'TeamHub'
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
