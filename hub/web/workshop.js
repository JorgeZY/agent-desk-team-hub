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
  submit,
  toast,
} from './ui.js'
import { palette } from './art.js'
import { sprite } from './sprites.js'

const format = 'agent-desk-16-v1'
const prompt = (
  description,
) => `请为我创作一个原创像素头像：${description || '背着相机、戴蓝色围巾的橘猫'}。
正面全身，居中，透明背景，轮廓清晰，脚靠近底边。用 4 到 8 种颜色，突出眼睛和标志性配件。
只返回 JSON 对象，format 为 "${format}"，pixels 为从上到下的 16 个字符串组成的数组。每行从左至右，恰好 16 个小写十六进制字符，每个字符代表一个像素。检查每行长度，不要附带 Markdown。
调色板：${palette.map((c, i) => i.toString(16) + '=' + (i ? c : '透明')).join('，')}。`

function parse(value) {
  if (value.length > 4096) throw Error('头像数据过长，请使用 16 × 16 的像素 JSON。')
  const raw = value
    .trim()
    .replace(/^```(?:json)?\s*/i, '')
    .replace(/```$/, '')
    .trim()
  let p
  if (/^[0-9a-f]{256}$/.test(raw)) p = raw
  else {
    let data
    try {
      data = JSON.parse(raw)
    } catch {
      throw Error('请粘贴 AI 返回的完整 JSON。')
    }
    if (!data || (data.format && data.format !== format)) throw Error('请使用 agent-desk-16-v1 格式。')
    p = data.pixels
    if (Array.isArray(p)) {
      if (p.length !== 16 || !p.every((r) => typeof r === 'string' && /^[0-9a-f]{16}$/.test(r)))
        throw Error('需要 16 行像素，每行恰好 16 个小写十六进制字符。')
      p = p.join('')
    }
  }
  if (typeof p !== 'string' || !/^[0-9a-f]{256}$/.test(p)) throw Error('像素编码无效，请检查头像规范。')
  if (p.replaceAll('0', '').length < 8 || new Set(p).size < 2)
    throw Error('头像需要至少 8 个可见像素和 2 种像素值。')
  return p
}
export function workshop() {
  const me = S.me
  main.innerHTML = `<section class="page-heading"><h1>个人形象</h1>${button('town', '返回小镇', 'left', 'soft')}</section>
    <form data-form="identity" id="identity" class="identity">
      <section class="panel self-card">
        <div class="portrait-view"><div id="my-sprite"></div><strong id="my-name"></strong></div>
        <label>显示名<input required maxlength="20" name="name" value="${e(me.name)}" autocomplete="nickname"></label>
        <fieldset><legend>预设形象</legend><div class="presets-grid">${portraits.map((p) => `<button type="button" data-action="chooseAvatar" data-portrait="${p.avatar}" title="${p.name}" aria-label="${p.name}">${avatar(p.avatar, 40)}</button>`).join('')}</div></fieldset>
        <div class="save-person"><small role="status" id="changes"></small>${submit('保存形象', 'check')}</div>
      </section>
      <section class="panel create-portrait">
       <h2>${icon('spark', 22)}用 AI 生成</h2>
       <label>描述你的形象<input id="idea" placeholder="背着相机、戴蓝色围巾的橘猫" maxlength="180"></label>
       <div class="code-row"><code id="avatar-command"></code>${button('copy', '复制', 'copy', 'mini', 'data-field="avatar-command"')}</div>
       <p class="small">粘贴到 Claude Code，确认预览后头像会自动更新。</p>
       <details class="import-avatar">
        <summary>用其他 AI 生成或导入头像</summary>
        <p class="small">复制规范给 AI，把返回的 JSON 粘贴到下方，在个人形象里预览并保存。</p>
        <div class="tools">${button('copy', '复制头像规范', 'copy', 'soft', 'data-field="spec"')}${button('uploadAvatar', '导入 JSON', 'upload', 'soft')}</div>
        <textarea id="spec" rows="6" readonly aria-label="头像生成规范"></textarea>
        <input type="file" accept=".json,application/json" id="avatar-file" hidden>
        <label>像素数据<textarea rows="4" id="pixels" placeholder='{"format":"agent-desk-16-v1", "pixels":[…]}' maxlength="4096"></textarea></label>
        <div class="tools">${button('previewAvatar', '预览头像', 'eye', 'soft')}${button('exportAvatar', '导出当前头像', 'download', 'bare')}</div>
       </details>
       <div class="fresh-avatar" hidden><span>头像或显示名已在其他会话更新。</span>${button('refreshAvatar', '载入新形象', 'user', 'mini')}</div>
      </section>
    </form>`
  let portrait = me.avatar
  const form = $('#identity'),
    name = form.elements.name
  function render() {
    $('#my-sprite').innerHTML = avatar(portrait, 112)
    $('#my-name').textContent = name.value.trim() || '我'
    const dirty = name.value.trim() !== me.name || portrait !== me.avatar
    $('#changes').textContent = dirty ? '未保存' : ''
    $('button[type=submit]', form).disabled = !dirty || !name.value.trim()
    $$('.presets-grid button').forEach((b) =>
      b.setAttribute('aria-pressed', b.dataset.portrait === portrait),
    )
    draw(true)
  }
  function generate() {
    const idea = $('#idea').value.trim() || $('#idea').placeholder
    $('#avatar-command').textContent = '/desk:avatar ' + idea
    $('#spec').value = prompt(idea)
  }
  name.oninput = render
  $('#idea').oninput = generate
  $('#idea').onkeydown = (event) => {
    if (event.key === 'Enter') event.preventDefault()
  }
  actions.chooseAvatar = (b) => {
    portrait = b.dataset.portrait
    render()
  }
  actions.uploadAvatar = () => $('#avatar-file').click()
  actions.previewAvatar = () => {
    portrait = parse($('#pixels').value)
    render()
    $('.portrait-view').scrollIntoView({ block: 'center' })
    toast('已载入预览，保存后才会更新')
  }
  $('#avatar-file').onchange = async (ev) => {
    const f = ev.target.files[0]
    ev.target.value = ''
    if (!f) return
    try {
      if (f.size > 4096) throw Error('请导入小于 4 KB 的头像 JSON。')
      const data = await f.text()
      if (!form.isConnected) return
      $('#pixels').value = data
      actions.previewAvatar()
    } catch (err) {
      fail(err)
    }
  }
  actions.exportAvatar = () => {
    const url = URL.createObjectURL(
      new Blob([JSON.stringify({ format, pixels: sprite(portrait).match(/.{16}/g) }, null, 2)], {
        type: 'application/json',
      }),
    )
    const a = document.createElement('a')
    a.href = url
    a.download = 'agent-desk-avatar.json'
    a.click()
    setTimeout(() => URL.revokeObjectURL(url), 2000)
  }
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
