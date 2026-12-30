import { $, S, actions, api, e, hint, icon, iconBtn, modal, show, toast } from './ui.js'
import { commandBox } from './agents.js'

// The cursor is tab-local. Only notification preferences survive logout.
let cursor = null,
  popup,
  timer,
  unavailable = false
const preferences = new Map()
const key = () => 'teamhub.alerts.' + S.me.id
function options() {
  const id = key()
  let value = preferences.get(id)
  try {
    value = JSON.parse(localStorage.getItem(id)) ?? value
  } catch {}
  return { page: value?.page !== false, desktop: value?.desktop === true }
}
function save(value) {
  preferences.set(key(), value)
  try {
    localStorage.setItem(key(), JSON.stringify(value))
  } catch {}
}
const supported = () => window.isSecureContext && 'Notification' in window && !unavailable
const allowed = () => supported() && Notification.permission === 'granted'

const toggle = (name, label, info, on, disabled = false) =>
  `<div class="alert-option"><div><h3>${e(label)}</h3><p class="small">${e(info)}</p></div>
  <button type="button" role="switch" aria-checked="${on}" aria-label="${e(label)}" data-action="toggleAlert" data-kind="${name}" ${disabled ? 'disabled' : ''}></button></div>`

actions.alerts = () => {
  const pref = options()
  const denied = supported() && Notification.permission === 'denied'
  const info = !window.isSecureContext
    ? '请用 HTTPS 或本机地址打开小镇。当前仍可使用站内提醒。'
    : !supported()
      ? '此浏览器无法显示桌面通知，可使用站内提醒。'
      : denied
        ? '通知已被阻止。请在浏览器的网站设置中允许通知。'
        : '切换到其他窗口也能收到通知。请保持小镇网页打开。'
  show(
    '提醒与交办',
    `<div class="alert-options">
      ${toggle('page', '站内提醒', '收到新委派或答复时，在小镇里提示。', pref.page)}
      ${toggle('desktop', '桌面通知', info, pref.desktop && allowed(), !supported() || denied)}
    </div>
    ${hint('通知只显示类型和数量。设置仅对本浏览器的当前账号生效。')}
    <section class="handoff-help">
      ${S.me?.isolated ? `<h3>在独立审核终端处理</h3>
      <p>授权后，在原会话输入 /hub:inbox。请在审核终端阅读问题并核对发送内容。</p>
      ${commandBox('/hub:inbox')}` : `<h3>交给原会话取件</h3>
      <p>在创建 Agent 的原会话中输入一次</p>
      ${commandBox('/hub:control on')}
      <p>保持 Claude Code 打开，在「问答」点「交给我的 Agent」。已配对并开启详情的小屏也能交办。默认在本机阅读终端查看正文。答复由你审核后发送。</p>
      <p class="small">用 <code>/hub:control off</code> 同时关闭两边的交办。会话提醒可用 <code>/hub:watch on</code> 单独开启。</p>`}
    </section>`,
  )
}

actions.toggleAlert = async (b) => {
  const account = S.me.id
  const kind = b.dataset.kind
  const on = b.getAttribute('aria-checked') !== 'true'
  if (kind === 'desktop' && on && !allowed()) {
    try {
      await Notification.requestPermission()
    } catch {
      unavailable = true
    }
    if (!b.isConnected || S.me?.id !== account) return
    if (!allowed()) {
      actions.alerts()
      toast('未开启桌面通知')
      return
    }
  }
  save({ ...options(), [kind]: on })
  b.setAttribute('aria-checked', String(on))
  if (!on && kind === 'page') actions.dismissAlert()
  if (!on && kind === 'desktop') popup?.close()
}

actions.dismissAlert = () => {
  clearTimeout(timer)
  $('#mail-alert').replaceChildren()
}
// Keep a background arrival visible on return, including after editing a form.
function showWhileVisible() {
  clearTimeout(timer)
  if (!document.hidden && !modal.open && $('#mail-alert').firstChild)
    timer = setTimeout(actions.dismissAlert, 15000)
}
document.addEventListener('visibilitychange', showWhileVisible)
modal.addEventListener('close', showWhileVisible)

export function resetAlerts() {
  actions.dismissAlert()
  popup?.close()
  popup = undefined
  cursor = null
}
export const activity = () => api('/letters/alerts', 'POST', { cursor })

export function receiveAlerts(box) {
  // S.sync has already rejected superseded responses and account switches.
  if (S.me?.id !== box.self || cursor === box.cursor) return
  cursor = box.cursor
  const { received = 0, answered = 0 } = box.notices
  const message = [
    received && received + ' 条新委派',
    answered && answered + ' 个提问收到答复',
  ].filter(Boolean).join('，')
  if (!message) return
  const pref = options()
  if (pref.page) {
    actions.dismissAlert()
    $('#mail-alert').innerHTML =
      `<button type="button" data-action="openAlert">${icon('mail', 22)}<span>${e(message)}</span>查看问答${icon('right', 16)}</button>` +
      iconBtn('dismissAlert', '关闭提醒', 'close')
    showWhileVisible()
  }
  if (pref.desktop && allowed() && (document.hidden || !document.hasFocus())) {
    try {
      const notification = new Notification('TeamHub · 问答', { body: message, tag: 'teamhub-mail' })
      popup = notification
      notification.onerror = () => {
        if (S.me?.id === box.self && popup === notification)
          toast('桌面通知未送达，请检查浏览器和系统设置。')
      }
      notification.onclick = () => {
        notification.close()
        if (S.me?.id !== box.self) return
        window.focus()
        if (!modal.open) actions.openAlert()
      }
    } catch {
      // Some mobile browsers expose permission APIs but reject this constructor.
      unavailable = true
      save({ ...pref, desktop: false })
      toast('浏览器无法显示桌面通知，请使用站内提醒。')
    }
  }
}
actions.openAlert = () => actions.mail()
