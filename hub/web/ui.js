import { face, room, town } from './art.js'
import { renderDesk } from './desk.js'

export const $ = (selector, root = document) => root.querySelector(selector)
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)]
export const S = {
  me: null,
  members: [],
  agents: [],
  links: [],
  letters: [],
  tab: 'town',
  filter: 'pending',
  pendingCount: 0,
  online: false,
  pins: [],
  celebration: 0,
  flight: 0,
  scene: null,
}
export const actions = {},
  forms = {}
export const main = $('#main'),
  modal = $('#modal')
export const e = (value) =>
  String(value ?? '').replace(
    /[&<>"']/g,
    (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' })[c],
  )
export const roles = [
  { avatar: 'fox', agent: '赤豆', species: '赤狐', role: '销售', skills: ['客户需求', '跟进'] },
  { avatar: 'raccoon', agent: '山狸', species: '小浣熊', role: '产品', skills: ['产品资料', '需求澄清'] },
  { avatar: 'chick', agent: '米粒', species: '小黄鸡', role: '售前', skills: ['演示排期', '解决方案'] },
  { avatar: 'snow', agent: '小雪', species: '雪狐', role: '前端', skills: ['界面', '交互'] },
  { avatar: 'panda', agent: '墨团', species: '熊猫', role: '后端', skills: ['接口', '数据模型'] },
  { avatar: 'mint', agent: '薄荷', species: '芽芽', role: '测试', skills: ['回归测试', '验收'] },
]
export const status = { available: '可协作', focus: '专注中', away: '暂离' }
export const member = (id) =>
  S.members.find((p) => p.id === id) ?? {
    id,
    name: '已离开的成员',
    avatar: 'panda',
    skills: [],
    role: '',
    agent: '',
  }
export const peers = () => S.members.filter((p) => p.active && p.id !== S.me.id)
export const date = (stamp) =>
  new Intl.DateTimeFormat('zh-CN', {
    month: 'numeric',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    hour12: false,
  }).format(stamp * 1000)
export function age(stamp) {
  const elapsed = Math.floor((Date.now() / 1000 - stamp) / 60)
  return elapsed < 1
    ? '刚刚'
    : elapsed < 60
      ? elapsed + ' 分钟前'
      : elapsed < 1440
        ? Math.floor(elapsed / 60) + ' 小时前'
        : date(stamp)
}
export const person = (p) => `${e(p.name)} · ${e(p.role)}`
export const busy = (p) => (!p.active ? '已停用' : !p.online ? '离线' : status[p.availability])
export const dot = (p) =>
  `<i class="dot ${p.online && p.active ? p.availability : 'off'}" aria-hidden="true"></i>`
const icons = {
  town: 'M2 10 8 4l6 6m-10 0v10h8V10m3-4h5v6l2 2m-8 6h6v-6h-5M7 20v-5h2v5',
  mail: 'M2 5h20v14H2z M2 6l10 8 10-8',
  pen: 'm4 16-1 5 5-1L21 7l-4-4z M14 6l4 4',
  send: 'M3 5 22 2l-6 20-5-9-8-8Zm8 8L22 2',
  user: 'M8 8a4 4 0 1 0 8 0 4 4 0 1 0-8 0 M4 21v-2a8 6 0 0 1 16 0v2',
  crew: 'M3 21v-3a6 5 0 0 1 12 0v3 M6 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M16 5a3 3 0 0 1 0 6 M17 14q4 1 4 5v2',
  add: 'M2 21v-3a6 5 0 0 1 12 0v3 M5 7a3 3 0 1 0 6 0 3 3 0 1 0-6 0 M18 6v8m-4-4h8',
  plus: 'M12 4v16 M4 12h16',
  check: 'M4 12l5 5 11-11',
  clock: 'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0 M12 7v6l4 2',
  search: 'M3 10a7 7 0 1 0 14 0 7 7 0 1 0-14 0 M15 15l6 6',
  down: 'm6 9 6 6 6-6',
  right: 'm9 6 6 6-6 6',
  next: 'M3 12h18m-7-7 7 7-7 7',
  lock: 'M5 10h14v11H5zM8 10V7a4 4 0 0 1 8 0v3M12 14v3',
  close: 'M5 5l14 14 M19 5 5 19',
  eye: 'M2 12q10-15 20 0-10 15-20 0 M9 12a3 3 0 1 0 6 0 3 3 0 1 0-6 0',
  copy: 'M9 8h12v13H9z M5 16H3V3h12v2',
  bin: 'M3 6h18M9 3h6M6 6l1 15h10l1-15M10 10v7m4-7v7',
  eraser: 'm3 13 10-10 8 8-10 10H8l-5-5z M7 9l9 8M9 21h12',
  undo: 'M3 10h12a6 6 0 0 1 0 12H8 M9 4l-6 6 6 6',
  redo: 'M21 10H9a6 6 0 0 0 0 12h7 M15 4l6 6-6 6',
  mirror: 'M12 3v18 M8 6v12H2z M16 6v12h6z',
  download: 'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
  upload: 'M12 15V3m-5 5 5-5 5 5M4 16v5h16v-5',
  plug: 'M8 3v5m8-5v5M4 8h16M6 8v4a6 6 0 0 0 12 0V8m-6 10v4',
  logout: 'M12 4H4v16h8M9 12h12m-5-5 5 5-5 5',
  help: 'M3 12a9 9 0 1 0 18 0 9 9 0 1 0-18 0 M9 9a3 3 0 1 1 4 3l-1 1v1m0 3h.1',
  paint: 'M3 16h5v5H3z M3 9h5v5H3z M3 2h5v5H3z M10 9h5v5h-5z M17 9h5v5h-5z M10 16h5v5h-5z',
  box: 'M3 7h18v13H3z M2 3h20v4H2z M9 11h6',
}
export const icon = (id, size = 18) =>
  `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true"><path d="${icons[id]}"/></svg>`
export const avatar = (id, size = 48) =>
  `<canvas class="avatar" width="32" height="32" style="width:${size}px;height:${size}px" data-face="${e(id)}" aria-hidden="true"></canvas>`
export const studio = (id, mode = 'idle', guest = '') =>
  `<canvas class="room" width="80" height="75" data-room="${e(id)}" data-mode="${mode}" data-guest="${e(guest)}" aria-hidden="true"></canvas>`
export const button = (action, label, symbol = '', style = '', attrs = '') =>
  `<button type="button" class="btn ${style}" data-action="${action}" ${attrs}>${symbol ? icon(symbol) : ''}${e(label)}</button>`
export const iconBtn = (action, label, symbol, attrs = '') =>
  `<button type="button" class="icon" data-action="${action}" aria-label="${e(label)}" title="${e(label)}" ${attrs}>${icon(symbol)}</button>`
export const submit = (label, symbol = 'next') =>
  `<button class="btn primary" type="submit">${e(label)}${icon(symbol)}</button>`
export const hint = (text, kind = 'lock') => `<p class="hint">${icon(kind, 16)}<span>${e(text)}</span></p>`
export const back = () => button('close', '取消', '', 'soft')
export const brand = () =>
  `<button class="brand" type="button" data-action="home">${avatar('fox', 40)}<b>Agent Desk</b><span>TEAM HUB</span></button>`

export async function api(path, method = 'GET', data) {
  const headers = { 'X-Desk': '1' }
  if (data) headers['Content-Type'] = 'application/json'
  let res
  try {
    res = await fetch('/api/v1' + path, {
      method,
      headers,
      body: data ? JSON.stringify(data) : undefined,
      cache: 'no-store',
      signal: AbortSignal.timeout(12000),
    })
  } catch {
    throw Error('暂时连不上小镇，请检查网络后重试')
  }
  const result = await res.json().catch(() => ({}))
  if (!res.ok) {
    if (res.status === 401 && S.me) S.expired()
    const err = new Error(typeof result.detail === 'string' ? result.detail : '请求失败，请稍后再试')
    err.status = res.status
    throw err
  }
  return result
}
export function toast(message) {
  const elem = document.createElement('div')
  elem.textContent = message
  const host = $('#toasts')
  if (modal.open) {
    elem.className = 'dialog-notice'
    elem.setAttribute('role', 'alert')
    $('.dialog-notice', modal)?.remove()
    modal.append(elem)
  } else host.replaceChildren(elem)
  setTimeout(() => elem.remove(), 3900)
}
export function show(title, body, kind = '') {
  modal.className = kind
  modal.innerHTML = `<div class="dialog-top"><h2 id="dialog-title">${e(title)}</h2>${iconBtn('close', '关闭', 'close')}</div><div class="dialog-body">${body}</div>`
  if (!modal.open) modal.showModal()
  modal.scrollTop = 0
  $('[autofocus]', modal)?.focus()
  draw(true)
}
export function close() {
  modal.close()
  modal.replaceChildren()
}
modal.addEventListener('cancel', () => {
  modal.replaceChildren()
})
actions.close = close
actions.copy = async (b) => {
  const field = document.getElementById(b.dataset.field)
  try {
    await navigator.clipboard.writeText(field.value ?? field.textContent)
    toast('已复制')
  } catch {
    if (field.select) field.select()
    else {
      const range = document.createRange()
      range.selectNodeContents(field)
      const selected = getSelection()
      selected.removeAllRanges()
      selected.addRange(range)
    }
    toast('文字已选中，请手动复制')
  }
}
let drawing = 0
const reduced = matchMedia('(prefers-reduced-motion: reduce)')
export function draw(force = false) {
  const t = performance.now()
  if (!force && (document.hidden || t - drawing < 125)) return
  drawing = t
  const now = reduced.matches ? 750 : t
  renderDesk($('#device-preview'), S.desk, now)
  $$('canvas[data-face]').forEach((c, i) => face(c, c.dataset.face, now + i * 126))
  $$('canvas[data-room]').forEach((c) =>
    room(c, c.dataset.room, now, c.dataset.mode, c.dataset.guest || null, 1, S.celebration > t),
  )
  const scene = $('#sky')
  if (!scene) return
  const cover = scene.hasAttribute('data-cover')
  const tiny = !cover && scene.clientWidth < 650
  const w = cover ? 380 : tiny ? 320 : 600,
    h = cover ? 182 : tiny ? 168 : 112
  if (scene.width !== w || scene.height !== h) {
    scene.width = w
    scene.height = h
  }
  const phase = 1 - (S.flight - t) / 1800
  const peaks = town(
    scene,
    {
      peer: 1,
      flight: phase >= 0 && phase <= 1 && !reduced.matches ? 1 : 0,
      phase,
      lights: S.pins.map((p) => p?.online),
      party: S.celebration > t && !reduced.matches,
    },
    now,
    cover,
  )
  if (!cover)
    $$('.pin').forEach((b, i) => {
      const peak = peaks[i]
      b.style.left = (peak[0] * 100) / w + '%'
      b.style.bottom = ((h - peak[1]) * 100) / h + '%'
    })
}
setInterval(() => draw(), 150)
export function fail(error) {
  console.error(error.message)
  toast(error.message)
  if (error.status === 409 && modal.open && !$('.reload', modal)) {
    const section = $('.dialog-body', modal)
    if (section && $('[data-letter]', modal)) {
      section.insertAdjacentHTML(
        'afterbegin',
        `<div class="reload">内容已变更，请先复制未保存的文字。${button('letter', '重新读取', '', 'mini', `data-id="${$('[data-letter]', modal).dataset.letter}"`)}</div>`,
      )
    }
  }
}
async function pending(target, fn) {
  if (target?.disabled) return
  const lock = target && !target.closest('.paint-tools,.presets-grid')
  if (lock) target.disabled = true
  try {
    await fn()
    draw(true)
  } catch (err) {
    fail(err)
  } finally {
    if (lock) target.disabled = false
  }
}
document.addEventListener('click', (event) => {
  const el = event.target.closest('button[data-action]')
  if (el && actions[el.dataset.action]) pending(el, () => actions[el.dataset.action](el))
})
document.addEventListener('submit', (event) => {
  event.preventDefault()
  const form = event.target,
    fn = forms[form.dataset.form]
  if (fn) pending(event.submitter, () => fn(Object.fromEntries(new FormData(form)), form))
})
