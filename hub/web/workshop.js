import {
  $,
  $$,
  S,
  actions,
  api,
  avatar,
  button,
  draw,
  e,
  forms,
  hint,
  iconBtn,
  main,
  roles,
  status,
  studio,
  submit,
  toast,
} from './ui.js'
import { palette, pixelGrid, presets } from './art.js'
import { sprite } from './sprites.js'

const empty = '0'.repeat(256)
export const fields = (p) => ({
  name: p.name,
  agent: p.agent,
  role: p.role,
  skills: p.skills,
  avatar: p.avatar,
  availability: p.availability,
  version: p.version,
})

export function workshop(agent) {
  const me = agent ? { ...agent, paused: String(agent.paused) } : fields(S.me)
  main.innerHTML = `
 <section class="page-heading"><div><span class="eyebrow">PIXEL STUDIO</span><h1>角色工坊</h1></div><span class="small">形象与专长会显示在团队小镇</span></section>
 <form data-form="workshop" class="workshop">
 <section class="profile panel">
  <h2>${agent ? '编辑项目角色' : '我的小镇形象'}</h2>
  <div class="choices presets-grid">${roles.map((p, i) => `<button type="button" data-action="preset" data-i="${i}" aria-pressed="${me.avatar === p.avatar}">${avatar(p.avatar, 47)}<b>${p.agent}</b><small>${p.role}</small></button>`).join('')}</div>
  ${
    agent
      ? `<p class="small">修改名片和形象会保留原会话绑定。已寄出的委派沿用原职责。</p>
  <div class="fields"><label>角色名<input required maxlength="20" name="name" value="${e(me.name)}"></label>
   <label>公开项目别名<input name="project" maxlength="32" value="${e(me.project)}"></label></div>
   <label>工作范围<input required maxlength="240" name="mission" value="${e(me.mission)}"></label>
   <label>接单状态<select name="paused"><option value="false">开放接单</option><option value="true" ${agent.paused ? 'selected' : ''}>暂停新委派，保留已有任务</option></select></label>`
      : `
  <p class="small">点击角色只更换形象。${button('applyRole', '套用角色名与专长', '', 'link')}</p>
  <div class="fields"><label>我的显示名<input name="name" required maxlength="20" value="${e(me.name)}"></label>
   <label>Agent 名字<input name="agent" required maxlength="20" value="${e(me.agent)}"></label></div>
  <div class="fields"><label>岗位 / 角色<input name="role" required maxlength="20" value="${e(me.role)}"></label>
   <label>协作状态<select name="availability">${Object.entries(status)
     .map(([k, v]) => `<option value="${k}" ${me.availability === k ? 'selected' : ''}>${v}</option>`)
     .join('')}</select></label></div>`
  }
  <label>擅长什么<input name="skills" value="${e(me.skills.join('，'))}" placeholder="例如，活动策划，用户调研" maxlength="142"><small>用逗号分隔，最多 8 项，每项不超过 16 字。</small></label>
  <div class="screen sample-room">${studio(me.avatar, 'work')}<div><span class="eyebrow">LIVE PREVIEW</span><h3 id="agentName"></h3><p id="ownerName"></p></div></div>
 </section>
 <section class="painter panel">
  <div class="between"><h2>自画像</h2><span class="mono">16 × 16 PX</span></div>
  <p class="small">直接在画布上涂色，或从默认形象开始改画。</p>
  <div class="paint-area">
   <div class="drawing"><canvas id="pixels" width="320" height="320" tabindex="0" aria-label="绘制像素，方向键移动，空格落笔，Delete 擦除"></canvas></div>
   <div class="paint-tools">${[
     ['pen', '画笔', 'pen'],
     ['erase', '橡皮擦', 'eraser'],
     ['mirror', '左右镜像', 'mirror'],
     ['undo', '撤销', 'undo'],
     ['redo', '重做', 'redo'],
     ['clear', '清空画布', 'bin'],
   ]
     .map(([id, label, sym]) => iconBtn(id, label, sym))
     .join('')}</div>
  </div>
  <div class="swatches">${palette
    .slice(1)
    .map(
      (c, i) =>
        `<button type="button" aria-label="颜色 ${c}" data-action="swatch" data-index="${i + 1}" style="--chip:${c}" title="${c}"></button>`,
    )
    .join('')}</div>
  <div class="between"><span id="drawing-status" class="small"></span>
   <div class="tools">${iconBtn('importPixels', '导入 JSON 形象', 'upload')}${iconBtn('exportPixels', '导出 JSON 形象', 'download')}</div></div>
  <input type="file" accept=".json,application/json" id="import-file" hidden>
  ${hint('形象文件只保存 256 个像素，不含个人资料。', 'paint')}
 </section>
 <div class="savebar"><span id="changes" class="small"></span>${button('resetProfile', '还原', '', 'soft')}${submit('保存角色', 'check')}</div>
 </form>`
  const form = $('[data-form=workshop]'),
    canvas = $('#pixels'),
    ctx = canvas.getContext('2d')
  let selected = me.avatar,
    color = '4',
    eraser = false,
    mirror = false,
    down = false,
    x = 7,
    y = 7,
    keyboard = false
  const hex = (i) => i.toString(16)
  let data = sprite(selected),
    undo = [],
    redo = []
  function preview() {
    $('#agentName').textContent = (agent ? form.elements.name : form.elements.agent).value || '未命名'
    $('#ownerName').textContent = (
      agent ? [S.me.name, form.elements.project.value] : [form.elements.name.value, form.elements.role.value]
    )
      .filter(Boolean)
      .join(' · ')
    $('#changes').textContent =
      selected !== me.avatar ||
      Object.entries(Object.fromEntries(new FormData(form))).some(
        ([k, v]) => v !== (k === 'skills' ? me.skills.join('，') : me[k]),
      )
        ? '有未保存的修改'
        : ''
  }
  function paint() {
    ctx.clearRect(0, 0, 320, 320)
    pixelGrid(ctx, data, 0, 0, 320)
    ctx.fillStyle = '#432c3528'
    for (let i = 0; i <= 16; i++) {
      ctx.fillRect(i * 20, 0, 1, 320)
      ctx.fillRect(0, i * 20, 320, 1)
    }
    if (keyboard) {
      ctx.lineWidth = 3
      ctx.strokeStyle = '#fff'
      ctx.strokeRect(x * 20 + 2, y * 20 + 2, 16, 16)
      ctx.lineWidth = 1
      ctx.strokeStyle = '#191324'
      ctx.strokeRect(x * 20 + 2, y * 20 + 2, 16, 16)
    }
    $('.sample-room canvas').dataset.room = selected === empty ? 'fox' : selected
    $('.sample-room canvas').style.opacity = selected === empty ? '.35' : '1'
    $$('[data-action=preset]').forEach((b, i) => b.setAttribute('aria-pressed', selected === presets[i]))
    $$('[data-action=swatch]').forEach((b, i) =>
      b.setAttribute('aria-pressed', !eraser && hex(i + 1) === color),
    )
    for (const [k, v] of Object.entries({ pen: !eraser, erase: eraser, mirror }))
      $('[data-action=' + k + ']').setAttribute('aria-pressed', v)
    $('[data-action=undo]').disabled = !undo.length
    $('[data-action=redo]').disabled = !redo.length
    if (!agent) $('[data-action=applyRole]').disabled = !presets.includes(selected)
    $('#drawing-status').textContent = presets.includes(selected)
      ? '默认形象 · 落笔后转为自绘'
      : data === empty
        ? '空白画布'
        : '正在使用自绘形象'
    preview()
    draw(true)
  }
  function save() {
    undo.push({ selected, data })
    if (undo.length > 80) undo.shift()
    redo = []
  }
  function history(from, to) {
    if (!from.length) return
    to.push({ selected, data })
    ;({ selected, data } = from.pop())
    paint()
  }
  function mark(cx, cy, remove = false) {
    const a = [...data]
    const c = remove || eraser ? '0' : color
    a[cx + 16 * cy] = c
    if (mirror) a[15 - cx + 16 * cy] = c
    data = selected = a.join('')
  }
  function point(ev) {
    const r = canvas.getBoundingClientRect(),
      coord = (v) => Math.min(15, Math.max(0, Math.floor(v * 16)))
    return [coord((ev.clientX - r.left) / r.width), coord((ev.clientY - r.top) / r.height)]
  }
  canvas.onpointerdown = (ev) => {
    if (!ev.isPrimary || ![0, 2].includes(ev.button)) return
    keyboard = false
    down = true
    canvas.setPointerCapture(ev.pointerId)
    save()
    ;[x, y] = point(ev)
    mark(x, y, ev.button === 2)
    paint()
  }
  canvas.onpointermove = (ev) => {
    if (!down || !canvas.hasPointerCapture(ev.pointerId)) return
    const [a, b] = point(ev),
      d = Math.max(Math.abs(a - x), Math.abs(b - y))
    if (!d) return
    for (let i = 1; i <= d; i++)
      mark(Math.round(x + ((a - x) * i) / d), Math.round(y + ((b - y) * i) / d), !!(ev.buttons & 2))
    x = a
    y = b
    paint()
  }
  canvas.oncontextmenu = (ev) => ev.preventDefault()
  canvas.onpointerup =
    canvas.onlostpointercapture =
    canvas.onpointercancel =
      () => {
        down = false
      }
  canvas.onkeydown = (ev) => {
    if (!['ArrowUp', 'ArrowDown', 'ArrowLeft', 'ArrowRight', ' ', 'Delete'].includes(ev.key)) return
    keyboard = true
    ev.preventDefault()
    if (ev.key === ' ' || ev.key === 'Delete') {
      save()
      mark(x, y, ev.key === 'Delete')
    } else {
      x = (16 + x + (ev.key === 'ArrowRight') - (ev.key === 'ArrowLeft')) % 16
      y = (16 + y + (ev.key === 'ArrowDown') - (ev.key === 'ArrowUp')) % 16
    }
    paint()
  }
  canvas.onblur = () => {
    keyboard = false
    paint()
  }
  actions.swatch = (b) => {
    eraser = false
    color = hex(Number(b.dataset.index))
    paint()
  }
  actions.pen = () => {
    eraser = false
    paint()
  }
  actions.erase = () => {
    eraser = true
    paint()
  }
  actions.undo = () => history(undo, redo)
  actions.redo = () => history(redo, undo)
  actions.clear = () => {
    save()
    selected = data = empty
    paint()
  }
  actions.mirror = () => {
    mirror = !mirror
    paint()
  }
  actions.preset = (b) => {
    save()
    selected = presets[b.dataset.i]
    data = sprite(selected)
    paint()
  }
  actions.applyRole = () => {
    const role = roles.find((r) => r.avatar === selected)
    if (!role) return
    for (const k of ['agent', 'role', 'skills'])
      form.elements[k].value = k === 'skills' ? role.skills.join('，') : role[k]
    preview()
  }
  actions.resetProfile = () => workshop(agent)
  actions.exportPixels = () => {
    if (data === empty) return toast('先画一个像素吧')
    const a = document.createElement('a')
    a.href = URL.createObjectURL(
      new Blob([JSON.stringify({ format: 'agent-desk-16-v1', pixels: data })], { type: 'application/json' }),
    )
    a.download = 'agent-desk-avatar.json'
    a.click()
    setTimeout(() => URL.revokeObjectURL(a.href), 1000)
  }
  actions.importPixels = () => $('#import-file').click()
  $('#import-file').onchange = async (ev) => {
    const file = ev.target.files[0]
    ev.target.value = ''
    if (!file) return
    try {
      if (file.size > 4096) throw Error()
      const obj = JSON.parse(await file.text())
      if (
        obj.format !== 'agent-desk-16-v1' ||
        typeof obj.pixels !== 'string' ||
        !/^[a-f0-9]{256}$/.test(obj.pixels) ||
        obj.pixels === empty
      )
        throw Error()
      save()
      selected = data = obj.pixels
      paint()
    } catch {
      toast('请选择工坊导出的有效 JSON 文件')
    }
  }
  form.oninput = preview
  forms.workshop = async (values) => {
    if (selected === empty) throw Error('请画一个形象或选择默认角色')
    const skills = [
      ...new Set(
        values.skills
          .split(/[,，、]/)
          .map((s) => s.trim())
          .filter(Boolean),
      ),
    ]
    if (skills.length > 8 || skills.some((s) => [...s].length > 16))
      throw Error('最多 8 项专长，每项不超过 16 字')
    const body = { ...values, skills, version: me.version, avatar: selected }
    if (agent) {
      if (!skills.length) throw Error('至少填写一项专长')
      if (/[\\/:]/.test(values.project)) throw Error('项目请填写公开别名')
      await api('/agents/' + agent.agent_id, 'PUT', { ...body, paused: values.paused === 'true' })
    } else S.me = await api('/me', 'PUT', body)
    $('#changes').textContent = ''
    await S.sync()
    S.go(agent ? 'agents' : 'town')
    if (agent) $('[data-action=agentFilter][data-value=mine]')?.click()
    toast(agent ? '已保存项目角色，绑定会话保持不变' : '角色已保存，同事可以看到新形象了')
  }
  paint()
}
