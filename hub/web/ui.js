import { face, room, town } from './art.js'

export const $ = (selector, root = document) => root.querySelector(selector)
export const $$ = (selector, root = document) => [...root.querySelectorAll(selector)]
// A background refresh with identical results should preserve keyboard focus and sprites.
export function updateList(selector, content) {
  const list = $(selector)
  if (list.rendered === content) return
  list.innerHTML = content
  list.rendered = content
}
export const S = {
  me: null,
  members: [],
  agents: [],
  tab: 'town',
  filter: 'pending',
  pendingCount: 0,
  celebration: 0,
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
export { portraits } from './sprites.js'
export const member = (id) =>
  S.members.find((p) => p.id === id) ?? { id, name: '已离开的成员', avatar: 'panda' }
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
export const person = (p) => e(p.name)
const icons = {
  left: 'M15 6l-6 6 6 6',
  locate:
    'M12 2v4m0 12v4M2 12h4m12 0h4 M4 12a8 8 0 1 0 16 0 8 8 0 1 0-16 0 M10 12a2 2 0 1 0 4 0 2 2 0 1 0-4 0',
  sun: 'M12 1v3m0 16v3M1 12h3m16 0h3M4 4l2 2m12 12 2 2M4 20l2-2M18 6l2-2M7 12a5 5 0 1 0 10 0 5 5 0 1 0-10 0',
  sunset: 'M2 18h20M5 22h14M6 15a6 6 0 1 1 12 0M12 2v3M3 6l2 2m16-2-2 2',
  moon: 'M20 15A9 9 0 0 1 9 4a9 9 0 1 0 11 11M18 2v6m-3-3h6',
  spark: 'M10 3l2 7 7 2-7 2-2 7-2-7-6-2 6-2z M19 2v6m-3-3h6',
  shuffle: 'M3 6h3c5 0 7 12 12 12h3m-3-3 3 3-3 3M3 18h3c2 0 3-1 4-3m4-6c1-2 2-3 4-3h3m-3-3 3 3-3 3',
  minus: 'M4 12h16',

  town: 'M2 10 8 4l6 6m-10 0v10h8V10m3-4h5v6l2 2m-8 6h6v-6h-5M7 20v-5h2v5',
  mail: 'M2 5h20v14H2z M2 6l10 8 10-8',
  bell: 'M5 10a7 7 0 0 1 14 0v3l2 4H3l2-4z M10 20a2.4 2.4 0 0 0 4 0 M12 2v1',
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
export const brand = () => `<button class="brand" type="button" data-action="home"><b>TeamHub</b></button>`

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
    if (field.closest('details')) field.closest('details').open = true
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
  const root = modal.open && !force ? modal : document
  $$('canvas[data-face]', root).forEach((c, i) => face(c, c.dataset.face, now + i * 126))
  $$('canvas[data-room]', root).forEach((c) =>
    room(c, c.dataset.room, now, c.dataset.mode, c.dataset.guest || null, 1, S.celebration > t),
  )
  if (root === modal) return
  const cover = $('#sky')
  if (cover) town(cover, { peer: 1 }, now, true)
  S.paintTown?.(now)
  if ($('#portrait-scene')) S.paintPortrait?.(now)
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
  const lock = target && !target.closest('.presets-grid,.map-view')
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
