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
  iconBtn,
  main,
  member,
  show,
  studio,
  toast,
} from './ui.js'
import { memberRoles } from './agents.js'
import { scene, width, height } from './scenery.js'

const perBlock = 10
const themes = ['sunset', 'moon', 'sun']
const lighting = ['黄昏', '夜晚', '白天']
const reduced = matchMedia('(prefers-reduced-motion: reduce)')
let map

const own = (p) => p.id === S.me.id
const directory = () => S.members.filter((p) => p.active)
const roles = (p) => S.agents.filter((a) => a.owner === p.id && (a.plugin_ready || own(p)))
function occupants() {
  const people = directory()
  // The viewer is always at the first landmark of their own block. The rest
  // keep their join order even when an agent changes its name or mission.
  return [...people.filter(own), ...people.filter((p) => !own(p))]
}
function locations(n) {
  if (n === 1) return [[320, 244]]
  if (n === 2)
    return [
      [270, 239],
      [390, 239],
    ]
  if (n === 3)
    return [
      [320, 249],
      [187, 223],
      [453, 223],
    ]
  if (n === 4)
    return [
      [262, 225],
      [387, 250],
      [124, 256],
      [512, 223],
    ]
  if (n === 5)
    return [
      [320, 251],
      [203, 218],
      [434, 216],
      [97, 257],
      [543, 257],
    ]
  if (n === 6)
    return [
      [320, 268],
      [200, 264],
      [435, 264],
      [140, 203],
      [380, 203],
      [506, 203],
    ]
  return [
    [320, 272],
    [207, 272],
    [435, 272],
    [147, 204],
    [385, 204],
    [505, 204],
    [264, 204],
    [88, 272],
    [551, 272],
    [50, 204],
  ]
}
function traveler(p, index, places) {
  const [x, y] = places[index]
  const roster = roles(p)
  const pets = roster.slice(0, 2)
  const showAdd = own(p) && !pets.length
  const id = e(p.id)
  return `<div class="party${own(p) ? ' self' : ''}" style="--x:${(x / width) * 100}%;--y:${(y / height) * 100}%;--step:${(index % 5) * -0.73}s" data-person="${id}">
    <button type="button" class="walker" data-action="profile" data-id="${id}" aria-label="${e(p.name)}${own(p) ? '，我' : ''}，${roster.length} 个 Agent">
      <span class="nameplate">${own(p) ? '<i>我</i>' : ''}<b>${e(p.name)}</b>${roster.length > 2 ? `<em>+${roster.length - 2}</em>` : ''}</span>
      ${avatar(p.avatar, 64)}
    </button>
    ${pets.map((a, i) => `<button type="button" class="companion pet${i}" data-action="agentCard" data-id="${a.agent_id}" title="${e(a.name)}" aria-label="查看 ${e(p.name)} 的 ${e(a.name)}">${avatar(a.avatar, 42)}<span>${e(a.name)}</span></button>`).join('')}
    ${showAdd ? `<button class="companion pet0 add-role" type="button" data-action="registerAgent" aria-label="创建我的 Agent" title="创建 Agent">${icon('plus', 19)}</button>` : ''}
  </div>`
}
function layout() {
  if (!map) return
  const { view, world, zoom } = map
  const w = view.clientWidth,
    h = view.clientHeight
  const old = map.unit
  const x = old ? (view.scrollLeft + map.lastWidth / 2) / old : width / 2
  const y = old ? (view.scrollTop + map.lastHeight / 2) / old : height / 2
  map.lastWidth = w
  map.lastHeight = h
  map.unit = Math.max(w / width, h / height, 1.22) * zoom
  world.style.width = Math.round(map.unit * width) + 'px'
  world.style.height = Math.round(map.unit * height) + 'px'
  world.style.setProperty('--px', map.unit + 'px')
  view.scrollLeft = x * map.unit - w / 2
  view.scrollTop = y * map.unit - h / 2
  map.shell.classList.toggle('can-drag', view.scrollWidth > w + 2 || view.scrollHeight > h + 2)
  $('#map-zoom-in').disabled = zoom >= 1.6
  $('#map-zoom-out').disabled = zoom <= 1
}
function aim(id, instant = false) {
  const i = occupants().findIndex((p) => p.id === id)
  if (!map || i < 0) return
  const block = Math.floor(i / perBlock)
  if (block !== map.block) {
    map.block = block
    populate()
  }
  const marker = $('[data-person="' + id + '"]')
  if (!marker) return
  const { view } = map
  view.scrollTo({
    left: marker.offsetLeft - view.clientWidth / 2,
    top:
      map.zoom === 1
        ? Math.max(0, view.scrollHeight - view.clientHeight) * 0.41
        : marker.offsetTop - view.clientHeight * 0.62,
    behavior: instant || reduced.matches ? 'instant' : 'smooth',
  })
  if (!instant) {
    $$('.party.highlight').forEach((p) => p.classList.remove('highlight'))
    marker.classList.add('highlight')
    $('.walker', marker).focus({ preventScroll: true })
    setTimeout(() => marker.classList.remove('highlight'), 1700)
  }
}
function populate() {
  const all = occupants()
  map.blocks = Math.max(1, Math.ceil(all.length / perBlock))
  map.block = Math.min(map.block, map.blocks - 1)
  const group = all.slice(map.block * perBlock, (map.block + 1) * perBlock)
  const places = locations(group.length)
  const layer = $('#walkers')
  layer.classList.toggle('small-group', group.length <= 3)
  layer.innerHTML = group.map((p, i) => traveler(p, i, places)).join('')
  $('#map-count').textContent = all.length + ' 位居民'
  $('#map-pager').hidden = map.blocks === 1
  $('#map-block').textContent = map.block + 1 + ' / ' + map.blocks
  draw(true)
}
function changeTime() {
  const next = (map.theme + 1) % themes.length
  const switcher = $('[data-action=skyTime]')
  switcher.innerHTML = icon(themes[map.theme], 19)
  switcher.title = '切换到' + lighting[next]
  switcher.setAttribute('aria-label', switcher.title)
  map.shell.dataset.light = themes[map.theme]
  S.paintTown = scene($('#town-canvas'), themes[map.theme])
  draw(true)
}
function hideResults() {
  const results = $('#town-results')
  if (!results) return
  results.hidden = true
  $('#finder').setAttribute('aria-expanded', 'false')
}
function lookup() {
  const input = $('#finder'),
    box = $('#town-results')
  const text = input.value.trim().toLowerCase()
  const hits = occupants().flatMap((p) => {
    const full = p.name.toLowerCase().includes(text)
    const matches = text
      ? roles(p).filter((a) => [a.name, a.project, ...a.skills].join(' ').toLowerCase().includes(text))
      : []
    return full || matches.length ? [{ p, matches }] : []
  })
  box.innerHTML =
    hits
      .map(
        ({
          p,
          matches,
        }) => `<button type="button" data-action="locate" data-id="${p.id}">${avatar(p.avatar, 34)}
    <span><strong>${e(p.name)}${own(p) ? '（我）' : ''}</strong><small>${e(matches.length ? matches.map((a) => a.name).join(' · ') : roles(p).length + ' 个 Agent')}</small></span>${icon('locate', 17)}</button>`,
      )
      .join('') || '<p>没有匹配的居民或 Agent</p>'
  box.hidden = false
  input.setAttribute('aria-expanded', 'true')
  draw(true)
}
function attachSearch() {
  const input = $('#finder'),
    box = $('#town-results')
  input.addEventListener('input', lookup)
  input.addEventListener('focus', lookup)
  input.addEventListener('click', lookup)
  $('#finder-box').addEventListener('focusout', (event) => {
    if (!event.currentTarget.contains(event.relatedTarget)) hideResults()
  })
  $('#finder-box').addEventListener('keydown', (event) => {
    const active = document.activeElement
    if (event.key === 'Escape') {
      hideResults()
      input.blur()
      return
    }
    if (event.key === 'Enter' && active === input && !event.isComposing) {
      if (box.hidden) lookup()
      $('button', box)?.click()
    }
    if (event.key === 'ArrowDown' || event.key === 'ArrowUp') {
      event.preventDefault()
      if (box.hidden) lookup()
      const list = [input, ...$$('button', box)]
      list[(list.indexOf(active) + (event.key === 'ArrowDown' ? 1 : list.length - 1)) % list.length].focus()
    }
  })
  // Keep a touch or mouse selection inside the results from cancelling itself.
  box.addEventListener('mousedown', (event) => event.preventDefault())
  map.shell.addEventListener('pointerdown', (event) => {
    if (!event.target.closest('#finder-box')) hideResults()
  })
}

function attachPan() {
  const { view, shell } = map
  let start,
    dragged = false
  view.addEventListener('pointerdown', (event) => {
    dragged = false
    if (event.pointerType === 'touch' || event.button !== 0 || !shell.classList.contains('can-drag')) return
    start = { x: event.clientX, y: event.clientY, left: view.scrollLeft, top: view.scrollTop }
  })
  view.addEventListener('pointermove', (event) => {
    if (!start || !event.buttons) return
    let dx = event.clientX - start.x,
      dy = event.clientY - start.y
    if (!dragged && Math.abs(dx) + Math.abs(dy) < 6) return
    dragged = true
    view.setPointerCapture(event.pointerId)
    view.scrollLeft = start.left - dx
    view.scrollTop = start.top - dy
    view.classList.add('panning')
  })
  const end = () => {
    start = null
    view.classList.remove('panning')
  }
  for (const key of ['pointerup', 'pointercancel', 'lostpointercapture']) view.addEventListener(key, end)
  view.addEventListener(
    'click',
    (event) => {
      if (dragged && event.detail) {
        event.preventDefault()
        event.stopImmediatePropagation()
      }
      dragged = false
    },
    true,
  )
}
actions.profile = (b) => {
  const p = member(b.dataset.id)
  if (!p.active) return toast('成员已离开小镇')
  const self = own(p),
    list = memberRoles(p.id)
  show(
    p.name,
    `<div class="residence">${studio(p.avatar, 'idle')}<div><strong>${roles(p).length} 个 Agent</strong>
    ${self ? button('workshop', '编辑形象', 'spark', 'link') : ''}</div></div>
    ${list || '<p class="small empty-roles">还没有公开的 Agent</p>'}
    ${self ? `<div class="form-actions">${button('registerAgent', '创建 Agent', 'plus', 'primary')}</div>` : ''}`,
    'narrow',
  )
}
actions.locate = (b) => {
  const id = b.dataset.id
  hideResults()
  $('#finder').value = ''
  aim(id)
}
actions.locateMe = () => aim(S.me.id)
actions.roster = () => {
  $('#finder').value = ''
  $('#finder').focus()
  lookup()
}
actions.skyTime = () => {
  map.theme = (map.theme + 1) % themes.length
  try {
    localStorage.setItem('desk.light', themes[map.theme])
  } catch {}
  changeTime()
}
actions.mapZoom = (b) => {
  const next = Math.min(1.6, Math.max(1, map.zoom + Number(b.dataset.dir) * 0.3))
  map.zoom = Number(next.toFixed(1))
  layout()
}
actions.district = (b) => {
  map.block = (map.block + map.blocks + Number(b.dataset.dir)) % map.blocks
  populate()
  aim(occupants()[map.block * perBlock]?.id, true)
}
export function enterTown() {
  main.innerHTML = `<section class="map-view" aria-label="团队小镇">
    <div class="map-scroll" tabindex="0" aria-label="小镇地图，可拖动浏览">
      <div class="town-world">
        <canvas id="town-canvas" width="${width}" height="${height}" aria-hidden="true"></canvas>
        <div class="shopfronts">
          ${[
            [69, 'guide', '咖啡馆 · 协作指南', 'help'],
            [188, 'workshop', '形象屋 · 个人形象', 'spark'],
            [320, 'mail', '邮局 · 问答', 'mail'],
            [450, 'agents', '图书馆 · 找 Agent', 'search'],
            [569, 'connect', '工坊 · 连接插件', 'plug'],
          ]
            .map(
              ([x, act, title, symbol]) =>
                `<button type="button" data-action="${act}" style="left:${(x / width) * 100}%" aria-label="${title}" title="${title}"><span>${icon(symbol, 15)}${title.split(' · ')[1]}</span></button>`,
            )
            .join('')}
        </div>
        <div id="walkers"></div>
      </div>
    </div>
    <div class="map-hud">
      <div id="finder-box">
        <label class="map-control">${icon('search', 18)}<input type="search" id="finder" autocomplete="off" maxlength="60" aria-label="找居民或 Agent" placeholder="找居民或 Agent" aria-expanded="false" aria-controls="town-results"></label>
        <div id="town-results" hidden></div>
      </div>
      <div class="map-control light">${iconBtn('skyTime', '切换时段', 'sunset')}</div>
    </div>
    <div class="map-dock">
      <div class="map-control"><button class="census" type="button" data-action="roster" aria-label="居民列表">${icon('crew', 18)}<span id="map-count"></span></button></div>
      <div class="map-control" id="map-pager" hidden>${iconBtn('district', '上一街区', 'left', 'data-dir="-1"')}<span id="map-block"></span>${iconBtn('district', '下一街区', 'right', 'data-dir="1"')}</div>
      <div class="map-control map-options">${iconBtn('locateMe', '回到我', 'locate')}<i></i>${iconBtn('mapZoom', '缩小', 'minus', 'id="map-zoom-out" data-dir="-1"')}${iconBtn('mapZoom', '放大', 'plus', 'id="map-zoom-in" data-dir="1"')}</div>
    </div>
  </section>`
  let theme = 0
  try {
    theme = Math.max(0, themes.indexOf(localStorage.getItem('desk.light')))
  } catch {}
  map = { theme, zoom: 1, block: 0, shell: $('.map-view'), view: $('.map-scroll'), world: $('.town-world') }
  attachPan()
  attachSearch()
  layout()
  refreshTown()
  aim(S.me.id, true)
  changeTime()
  map.observer = new ResizeObserver(layout)
  map.observer.observe(map.view)
}
export function refreshTown() {
  if (!map) return
  const hash = JSON.stringify([S.members, S.agents])
  if (map.hash === hash) return
  map.hash = hash
  populate()
  if (!$('#town-results').hidden) lookup()
}
export function leaveTown() {
  map?.observer.disconnect()
  map = null
  S.paintTown = null
}
