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
  fail,
  forms,
  icon,
  main,
  portraits,
  show,
  submit,
  toast,
} from './ui.js'
import { pixelGrid } from './art.js'
import { designOf, fields, lookKey, pocket } from './avatar.mjs'
import { downloadPortrait, exportPortrait, jsonLimit, parsePortrait, readPortrait } from './avatar-file.js'
import { inspirations, isAnimal, labels, prompt } from './looks.js'
import { overlook } from './overlook.js'
import { sprite } from './sprites.js'

const ideas = [
  ['旅行摄影师', '戴着蓝色围巾、背着相机的橘猫'],
  ['海边邮差', '短发、蓝色制服、红围巾，戴鸭舌帽的海边邮差'],
  ['夜班天文学家', '戴圆眼镜、捧着一颗小星星的紫发天文学家'],
]
const tiles = (items, size) =>
  items
    .map(
      (p) =>
        `<button type="button" data-action="chooseAvatar" data-portrait="${p.avatar}" title="${p.name}" aria-label="${p.name}">${avatar(p.avatar, size)}<span>${p.name}</span></button>`,
    )
    .join('')

function controls() {
  return ['hair', 'color', 'skin', 'outfit', 'coat', 'scarf', 'hat', 'glasses', 'item']
    .map(
      (k) =>
        `<label>${labels[k][0]}<select data-part="${k}">${fields[k].map((value, i) => `<option value="${value}">${labels[k][i + 1]}</option>`).join('')}</select></label>`,
    )
    .join('')
}

export function workshop() {
  const me = S.me
  main.innerHTML = `<section class="page-heading"><h1>个人形象</h1>${button('town', '返回小镇', 'left', 'soft')}</section>
    <form data-form="identity" id="identity" class="identity">
      <section class="panel self-card">
        <div class="portrait-view">
          <canvas id="portrait-scene" width="240" height="96" aria-hidden="true"></canvas>
          <button type="button" data-action="zoomAvatar" aria-label="放大查看形象" class="zoom-avatar">
            <span id="my-sprite"></span><span id="portrait-size"></span>
          </button>
          <strong id="my-name"></strong>
          <button type="button" data-action="restoreAvatar" hidden>还原形象</button>
        </div>
        <div>
          <div class="gallery-heading">
            <div class="look-switch" role="group" aria-label="造型列表">
              <button type="button" data-action="gallery" data-group="new" aria-controls="new-looks" aria-pressed="true">精细造型</button>
              <button type="button" data-action="gallery" data-group="classic" aria-controls="classic-looks" aria-pressed="false">经典预设</button>
            </div>
            ${button('shuffleLooks', '换一组', 'shuffle', 'link')}
          </div>
          <div class="presets-grid" id="new-looks">${tiles(inspirations(), 64)}</div>
          <div hidden id="classic-looks" class="presets-grid">${tiles(portraits, 48)}</div>
        </div>
        <details id="tailor" hidden>
          <summary>调整造型细节</summary>
          <div class="look-options">${controls()}</div>
        </details>
        <div class="save-person"><label>显示名<input required maxlength="20" name="name" value="${e(me.name)}" autocomplete="nickname"></label>
          <small role="status" id="changes"></small>${submit('保存形象', 'check')}</div>
      </section>
      <section class="panel create-portrait">
        <div class="pocket-sample">
          <canvas id="pocket-preview" width="16" height="16" aria-label="设备上的像素形象"></canvas>
          <div><strong>小屏预览</strong><span>16 × 16 像素</span></div>
          <div class="exports">${button('exportAvatar', '导出 JSON', 'download', 'mini')}${button('exportPng', '导出 PNG', 'download', 'mini')}</div>
        </div>
        <div class="generator-kind">
          <h2>${icon('spark', 22)}用 AI 生成</h2>
          <select id="kind" aria-label="AI 生成格式">
            <option value="design">动态造型 · 64 × 64</option>
            <option value="64">自由像素 · 64 × 64</option>
            <option value="32">自由像素 · 32 × 32</option>
          </select>
        </div>
        <div class="idea-section">
          <label>描述你的形象<input id="idea" placeholder="${ideas[0][1]}" maxlength="180"></label>
          <div class="suggestions">${ideas.map(([name], index) => `<button type="button" data-action="idea" data-idea="${index}">${name}</button>`).join('')}</div>
        </div>
        <div class="command-sample">
          <div class="code-row"><code id="avatar-command"></code>${button('copy', '复制', 'copy', 'mini', 'data-field="avatar-command"')}</div>
          <p class="small">粘贴到 Claude Code，预览后由你确认更新。</p>
        </div>
        <div class="portrait-files">
          ${button('uploadAvatar', '导入 PNG 或 JSON', 'upload', 'soft')}
          ${button('copy', '复制头像规范', 'copy', 'soft', 'data-field="spec"')}
        </div>
        <input type="file" accept=".json,application/json,.png,image/png" id="avatar-file" hidden>
        <details class="import-avatar">
          <summary>查看规范或粘贴 JSON</summary>
          <p class="small">也可以把上面的规范发给其他 AI。透明背景的 PNG 会在浏览器中转为像素图。</p>
          <textarea id="spec" rows="6" readonly aria-label="头像生成规范"></textarea>
          <label>头像数据<textarea rows="4" id="pixels" placeholder='{"format":"agent-desk-look-v1","design":{"hair":"braids","item":"book"}}' maxlength="${jsonLimit}"></textarea></label>
          <div class="tools">${button('previewAvatar', '预览头像', 'eye', 'soft')}</div>
        </details>
        <div class="fresh-avatar" hidden><span>头像或显示名已在其他会话更新。</span>${button('refreshAvatar', '载入新形象', 'user', 'mini')}</div>
      </section>
    </form>`

  let portrait = me.avatar,
    round = 0,
    revision = 0
  S.paintPortrait = overlook($('#portrait-scene'))
  const form = $('#identity'),
    name = form.elements.name
  const parts = $$('[data-part]', form)
  function render() {
    $('#my-sprite').innerHTML = avatar(portrait, 128)
    const screen = $('#pocket-preview').getContext('2d')
    screen.clearRect(0, 0, 16, 16)
    pixelGrid(screen, pocket(sprite(portrait)), 0, 0, 16)
    $('#my-name').textContent = name.value.trim() || '我'
    const dirty = name.value.trim() !== me.name || portrait !== me.avatar
    $('#changes').textContent = dirty ? '未保存' : ''
    $('button[type=submit]', form).disabled = !dirty || !name.value.trim()
    $$('.presets-grid button').forEach((b) =>
      b.setAttribute('aria-pressed', sprite(b.dataset.portrait) === sprite(portrait)),
    )
    const design = designOf(portrait)
    $('#tailor').hidden = !design
    if (design) {
      for (const el of parts) {
        el.value = design[el.dataset.part]
        el.disabled = el.dataset.part === 'skin' && isAnimal(design)
      }
    }
    draw(true)
    const side = $('#my-sprite canvas').width
    $('#portrait-size').innerHTML = icon('search', 14) + side + ' × ' + side + (design ? ' · 动态' : '')
    $('[data-action="restoreAvatar"]').hidden = portrait === me.avatar
  }
  function generate() {
    const idea = $('#idea').value.trim() || $('#idea').placeholder
    const mode = $('#kind').value
    const kind = mode === 'design' ? '64×64 动态造型' : mode + '×' + mode + ' 自由像素'
    $('#avatar-command').textContent = '/desk:avatar ' + kind + '，' + idea
    $('#spec').value = prompt(idea, mode)
    $$('.suggestions button').forEach((b) =>
      b.setAttribute('aria-pressed', ideas[b.dataset.idea][1] === idea),
    )
  }
  actions.idea = (b) => {
    $('#idea').value = ideas[b.dataset.idea][1]
    generate()
    $('#idea').focus()
  }
  name.oninput = render
  $('#idea').oninput = generate
  $('#kind').onchange = generate
  $('#idea').onkeydown = (event) => {
    if (event.key === 'Enter') event.preventDefault()
  }
  function select(key) {
    revision++
    portrait = key
    render()
  }
  for (const el of parts)
    el.onchange = () => {
      select(lookKey(Object.fromEntries(parts.map((p) => [p.dataset.part, p.value]))))
    }
  actions.gallery = (b) => {
    const classic = b.dataset.group === 'classic'
    $('#classic-looks').hidden = !classic
    $('#new-looks').hidden = classic
    $('[data-action="shuffleLooks"]').hidden = classic
    $$('.look-switch button').forEach((btn) => btn.setAttribute('aria-pressed', btn === b))
  }
  actions.shuffleLooks = () => {
    $('#new-looks').innerHTML = tiles(inspirations(++round), 64)
    render()
  }
  actions.chooseAvatar = (b) => select(b.dataset.portrait)
  actions.restoreAvatar = () => select(me.avatar)
  actions.zoomAvatar = () => {
    show(
      '形象预览 · ' + $('#portrait-size').textContent,
      `<div class="portrait-zoom">${avatar(portrait, 256)}</div>
       <div class="tools">${button('exportAvatar', '导出 JSON', 'download', 'soft')}${button('exportPng', '导出 PNG', 'download', 'soft')}</div>`,
      'narrow',
    )
  }
  actions.uploadAvatar = () => $('#avatar-file').click()
  function imported(key) {
    select(key)
    $('.portrait-view').scrollIntoView({ block: 'center' })
    toast('已载入预览，保存后才会更新')
  }
  actions.previewAvatar = () => imported(parsePortrait($('#pixels').value))
  $('#avatar-file').onchange = async (ev) => {
    const f = ev.target.files[0]
    ev.target.value = ''
    if (!f) return
    const current = ++revision
    try {
      const key = await readPortrait(f)
      if (!form.isConnected || current !== revision) return
      $('#pixels').value = JSON.stringify(exportPortrait(key), null, 2)
      imported(key)
    } catch (err) {
      if (form.isConnected && current === revision) fail(err)
    }
  }
  actions.exportAvatar = () => downloadPortrait(portrait, false)
  actions.exportPng = () => downloadPortrait(portrait, true)
  actions.refreshAvatar = () => {
    if (!$('#changes').textContent || confirm('放弃当前修改，载入新形象？')) workshop()
  }
  forms.identity = async (data) => {
    S.me = await api('/me', 'PUT', { version: me.version, name: data.name.trim(), avatar: portrait })
    $('#changes').textContent = ''
    await S.sync()
    S.go('town')
    toast('形象已保存')
  }
  form.dataset.version = me.version
  render()
  generate()
}
export function refreshPortrait() {
  const form = $('#identity')
  if (!form || Number(form.dataset.version) === S.me.version) return
  if ($('#changes').textContent || $('#pixels').value || $('#idea').value) $('.fresh-avatar').hidden = false
  else workshop()
}
