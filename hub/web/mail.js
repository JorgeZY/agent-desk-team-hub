import {
  $,
  $$,
  S,
  actions,
  age,
  api,
  avatar,
  button,
  close,
  date,
  draw,
  e,
  fail,
  forms,
  hint,
  icon,
  main,
  member,
  person,
  show,
  studio,
  submit,
  toast,
  updateList,
} from './ui.js'
import { commandBox, findAgent, resumeLink } from './agents.js'
import { scanner } from './scan.mjs'

// Only legacy mail still has editable fields in the browser. Fetch fixed
// public rules without attaching any draft data to the request.
let scan
async function checkDraft(data) {
  if (!scan) {
    try {
      const rules = await fetch('/assets/sensitive.json', { cache: 'no-store', signal: AbortSignal.timeout(6000) })
      if (!rules.ok) throw Error()
      scan = scanner(await rules.json())
    } catch {
      throw Error('未能加载敏感信息检查规则，草稿未上传。请刷新后重试。')
    }
  }
  const warning = scan(data)
  if (warning) throw Error(warning)
}

const states = {
  draft: '待发送',
  open: '待确认',
  accepted: '已确认',
  replied: '已答复',
  done: '已完成',
  declined: '已婉拒',
  cancelled: '已撤回',
  expired: '已过期',
}
const stages = {
  prepare: '保存草稿',
  edit: '修改草稿',
  publish: '已寄出',
  accept: '已确认',
  release: '已发布答复',
  done: '已完成',
  decline: '已婉拒',
  cancel: '撤回请求',
  expire: '超过时限',
  disable: '成员已停用',
}
const mine = (l) => l.sender === S.me.id
const reference = (l) => '#' + l.id.slice(0, 8)
const participant = (l) => S.me && (l.sender === S.me.id || l.recipient === S.me.id)
const other = (l) => member(mine(l) ? l.recipient : l.sender)
const label = (l) => {
  if (l.by_plugin && l.state === 'accepted') return l.picked_at ? '已取件' : '待取件'
  return l.state === 'accepted' && l.picked_at ? '处理中' : states[l.state]
}
const tag = (l) => `<span class="state ${l.state}">${label(l)}</span>`
const boxes = { pending: '待我处理', received: '问我的', sent: '我问的' }
let offset = 0,
  pageRequest = 0,
  searchTimer
const pageLength = 25
// A new letter freezes both designs. Older questions can still use the current
// directory entries. The visitor never changes the sender or the addressee.
const visitor = (l) => l.sender_avatar || member(l.sender).avatar
const target = (l) => l.target_avatar || findAgent(l.agent_id)?.avatar || member(l.recipient).avatar
const handoffButton = (l) => {
  if (!l.handoff) return ''
  const queued = !!l.handoff.queued_until
  return button(
    'handoff',
    queued ? (l.handoff.reserved ? '已预留' : '已排队') : '交给我的 Agent',
    queued ? 'clock' : 'spark',
    queued ? 'soft' : 'primary',
    `data-id="${l.id}" data-version="${l.version}" data-offer="${l.handoff.offer}" ${queued ? 'disabled' : ''}`,
  )
}
function row(l) {
  const p = other(l)
  const pair = l.by_plugin && l.agent_id
  const route =
    pair && !mine(l)
      ? '来自 ' + [p.name, l.from_agent].filter(Boolean).join(' · ') + ' → ' + l.agent_name
      : (mine(l) ? '发给 ' : '来自 ') + [p.name, l.agent_name].filter(Boolean).join(' · ')
  const handoff = handoffButton(l)
  return `<div class="mail-entry"><button type="button" data-action="letter" data-id="${l.id}" class="mail-row">
 ${pair ? `<span class="mail-pair" aria-hidden="true">${avatar(visitor(l), 40)}<i></i>${avatar(target(l), 40)}</span>` : avatar(findAgent(l.agent_id)?.avatar || p.avatar, 46)}
 <span class="mail-subject"><strong>${e(route)}</strong><small>${reference(l)}<span class="mail-age"> · ${age(Math.max(l.updated, l.picked_at || 0))}</span></small></span>
 ${l.delivery_hold ? `<small class="tag">${l.delivery_hold === 'isolation_required' ? '需隔离' : '已暂停'}</small>` : tag(l)}${icon('right', 16)}</button>${handoff}</div>`
}
export function mailPage() {
  main.innerHTML = `<section class="page-heading"><div><h1>我的问答</h1><span class="small">仅显示未完成的问答</span></div>
 ${button('alerts', '提醒与交办', 'bell', 'soft')}</section>
 <div class="mail-tools"><nav class="filters" aria-label="筛选问题">${Object.entries(boxes)
   .map(([k, v]) => button('filter', v, '', 'bare', `data-value="${k}"`))
   .join('')}</nav>
 <label class="search">${icon('search')}<input type="search" id="mail-search" aria-label="搜索成员或 Agent" placeholder="搜索成员或 Agent" autocomplete="off"></label></div>
 <div id="letters" class="panel"></div><div id="more"></div>`
  offset = 0
  $('#mail-search').maxLength = 60
  $('#mail-search').addEventListener('input', () => {
    pageRequest++
    offset = 0
    clearTimeout(searchTimer)
    searchTimer = setTimeout(renderMail, 200)
  })
  renderMail()
}
export async function renderMail() {
  const field = $('#mail-search')
  if (!field) return
  const account = S.me.id,
    q = field.value.trim(),
    seq = ++pageRequest
  const query = new URLSearchParams({ q, limit: pageLength, offset, view: S.filter })
  let result
  try {
    result = await api('/letters?' + query)
  } catch (err) {
    if (seq === pageRequest) fail(err)
    return
  }
  if (seq !== pageRequest || !field.isConnected || S.me?.id !== account) return
  const found = result.items
  if (!found.every(participant)) return S.expired()
  const progressPanel = $('#modal [data-progress]')
  if (progressPanel) {
    const current = found.find((l) => l.id === progressPanel.dataset.progress)
    if (!current || progressKey(current) !== progressPanel.dataset.status)
      refreshProgress(progressPanel, seq).catch(fail)
  }
  if (offset && !found.length) {
    offset = 0
    return renderMail()
  }
  $$('[data-action=filter]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.value === S.filter))
  updateList(
    '#letters',
    found.map((l) => row(l)).join('') ||
      `<div class="empty">${studio('chick', 'letter')}<h3>${q ? '没有匹配的问题' : S.filter === 'pending' ? '目前都处理完了' : '没有进行中的问题'}</h3><p>${q ? '试试同事或 Agent 的名字。' : '在项目会话中用 /hub:delegate 提问。'}</p>${button('agents', '找 Agent', 'crew', 'soft')}</div>`,
  )
  updateList(
    '#more',
    result.total > pageLength
      ? `<div class="between">
   ${button('newer', '上一页', '', 'soft', offset ? '' : 'disabled')}<small>${offset + 1}–${offset + found.length} / ${result.total}</small>
   ${button('older', '下一页', '', 'soft', result.more ? '' : 'disabled')}</div>`
      : '',
  )
  draw(true)
}
actions.filter = (b) => {
  offset = 0
  S.filter = b.dataset.value
  renderMail()
}
actions.newer = async () => {
  offset = Math.max(0, offset - pageLength)
  await renderMail()
  window.scrollTo(0, 0)
}
actions.older = async () => {
  offset += pageLength
  await renderMail()
  window.scrollTo(0, 0)
}
actions.mail = () => {
  actions.dismissAlert()
  S.filter = 'pending'
  S.go('mail')
}
actions.handoff = async (b) => {
  const { id, version, offer } = b.dataset
  const account = S.me.id
  try {
    await api('/letters/' + id + '/start', 'POST', { version: Number(version), offer })
    if (S.me?.id === account)
      toast('已排队，等待原会话确认接单。答复须由你审核后发送。')
  } catch (error) {
    // A screen tap may have committed while the web button was still visible.
    // Consult the current envelope, never retry a stale approval.
    const uncertain = !error.status || error.status >= 500 || error.status === 408
    if ((!uncertain && error.status !== 409) || S.me?.id !== account) throw error
    const current = await api('/letters/' + id).catch(() => null)
    if (S.me?.id !== account) return
    if (current?.recipient === account && current.state === 'open' && current.handoff?.queued_until)
      toast('这条问题已排队，等待原会话确认接单。')
    else if (current?.recipient === account && ['accepted', 'replied'].includes(current.state))
      toast(current.state === 'replied' ? '这条问题已经答复。' : '原会话已经接单，无需重复交办。')
    else if (uncertain) throw Error('交办结果待核实。请先刷新进度，避免重复操作。')
    else throw error
  } finally {
    if (S.me?.id === account) await S.sync()
  }
}

// Pre-plugin drafts can be finished without exposing the old composer for new mail.
function editDraft(l) {
  if (l.by_plugin || !mine(l) || l.state !== 'draft') return
  const role = findAgent(l.agent_id)
  if (l.agent_id && (!role || role.paused || role.plugin_ready))
    return toast('该名片已升级、暂停或不可用。请丢弃旧草稿，在原会话里重新委派。')
  show(
    '修改旧版草稿',
    `<form data-form="editDraft">
    <p>收件人 · ${person(other(l))}${role ? ' · ' + e(role.name) : ''}</p>
    <label>标题<input required maxlength="60" name="topic" value="${e(l.topic)}"></label>
    <label>问题<textarea required maxlength="2000" name="question" rows="6">${e(l.question)}</textarea></label>
    <label>有效期（小时）<input type="number" required min="1" max="168" name="ttl" value="${l.ttl}"></label>
    <div class="form-actions">${button('letter', '返回', '', 'soft', `data-id="${l.id}"`)}${submit('保存并预览', 'eye')}</div>
  </form>`,
  )
  forms.editDraft = async (data) => {
    await checkDraft(data)
    const letter = await api('/letters/' + l.id, 'PUT', {
      ...data,
      ttl: Number(data.ttl),
      recipient: l.recipient,
      agent_id: l.agent_id,
      agent_version: role?.version ?? null,
      version: l.version,
    })
    view(letter)
    await S.sync()
  }
}

const section = (title, body, source = '', kind = '') =>
  `<section class="sheet ${kind}"><h3>${e(title)}</h3><p>${e(body)}</p>${source ? `<small>来源 · ${e(source)}</small>` : ''}</section>`
const act = (action, label, look, symbol = '') =>
  button('transition', label, symbol, look, `data-step="${action}"`)
const progressKey = (l) => [l.version, l.picked_at, l.handoff?.offer, l.handoff?.queued_until,
  l.handoff?.reserved, l.delivery_hold].join('/')
async function refreshProgress(panel, seq) {
  const account = S.me.id
  const l = await api('/letters/' + panel.dataset.progress)
  if (pageRequest === seq && panel.isConnected && S.me?.id === account && participant(l) && l.by_plugin)
    progress(l)
}
function handleIncoming(l) {
  if (S.me?.isolated) {
    if (!findAgent(l.agent_id)?.isolated)
      return '<p>这条委派属于旧配置。请先处理迁移或请发件人撤回后重新委派。</p>'
    return `<p>先在独立审核终端授权，再回到原会话接单。仅在审核终端编辑和发送。</p>
      ${commandBox('/hub:control start ' + l.id)}${resumeLink()}`
  }
  if (l.handoff?.reserved)
    return `<p>原会话已预留，正在核对能否接单。预留到 ${date(l.handoff.queued_until)} 失效，届时可刷新进度。</p>`
  if (l.handoff?.queued_until)
    return `<p>已排队，等待原会话接单。最晚等到 ${date(l.handoff.queued_until)}，超时后可重新交办。</p>`
  if (l.handoff)
    return `<p>交给 ${e(l.agent_name)} 后，原会话会确认接单并取件。默认在本机阅读终端查看正文。答复须由你另行审核发送。</p>${handoffButton(l)}`
  if (findAgent(l.agent_id)?.paused)
    return '<p>这个 Agent 已暂停，请回到原会话恢复接收。</p>'
  return `<p>将这条命令复制到创建 ${e(l.agent_name)} 的 Claude Code 会话，手动接单并取件。默认在本机阅读终端查看正文。答复由你审核后发送。</p>
    ${commandBox('/hub:control start ' + l.id)}
    <p class="small">在原会话输入 <code>/hub:control on</code> 并保持打开，这里就会出现「交给我的 Agent」。有小屏时，两边都能交办。</p>
    ${resumeLink()}`
}
function progressCommand(l, sender) {
  if (S.me?.isolated) {
    if (sender && l.state === 'replied') return '/hub:inbox ' + l.id
    return '/hub:inbox'
  }
  if (sender && ['open', 'accepted'].includes(l.state)) return '/hub:inbox 进度 ' + l.id
  if (!sender && l.state === 'accepted')
    return (l.picked_at ? '/hub:reply ' : '/hub:control start ') + l.id
  if (sender && l.state === 'replied') return '/hub:inbox ' + l.id
  return '/hub:inbox 信封 ' + l.id
}
function holdMessage(hold) {
  if (hold === 'isolation_required')
    return `<p>这封信保留隔离保护。请切回隔离模式继续处理。</p>${button('security', '安全与隐私', 'lock', 'soft')}`
  if (hold === 'peer_suspended')
    return '<p>这封信已暂停，等待对方恢复隔离处理。新委派仍可使用当前模式。</p>'
  return '<p>双方协作模式已变化。请核对设置，或由发件人撤回后重新委派。</p>'
}
function progress(l) {
  const peer = other(l),
    sender = mine(l)
  const words = {
    open: '等待对方确认。',
    accepted: sender
      ? l.picked_at
        ? '对方原会话已取件，等待对方审核并发送答复。'
        : '对方已接单，等待原会话取件。'
      : l.picked_at
        ? '已有取件回执。请在原会话核对阅读状态和草稿。若任务中断且没有草稿，可用下方命令继续答复。'
        : '已接单，等待原会话取件。若失联，请先核对原会话。旧许可最长 90 秒失效，之后可在原会话手动继续。',
    replied: sender ? '回到发起委派的会话，查看已发布的答复。' : '答复已发布。',
  }
  if (S.me?.isolated && l.state === 'accepted' && !sender)
    words.accepted = '已接单。请在独立审核终端继续起草和确认。'
  const action = progressCommand(l, sender)
  const direction = (sender ? '发给 ' : '来自 ') + peer.name
  const courier = l.from_agent ? (sender ? l.from_agent + ' 送信' : l.from_agent) : ''
  const mode = ['replied', 'done'].includes(l.state) ? 'returning' : 'delivery'
  show(
    '问题进度',
    `<div class="screen sample-room delivery-room">${studio(target(l), mode, visitor(l))}
   <div><span class="eyebrow">${e(direction)}${courier ? `<span> · ${e(courier)}</span>` : ''}</span>
   <h3>${e(l.agent_name)}</h3>${l.project ? `<small>${e(l.project)}</small>` : ''}</div>
   ${l.mission ? `<p>${e(l.mission)}</p>` : ''}</div>
   <div class="between" data-progress="${l.id}" data-status="${progressKey(l)}"><h3>问题 ${reference(l)}</h3>${tag(l)}</div>
   <div class="timeline">${[
     ['已发出', l.sent],
     ['已确认', l.accepted],
     ['已取件', l.picked_at],
     ['已答复', l.replied_at],
     [label(l), !['open', 'accepted'].includes(l.state) ? l.updated : null],
   ]
     .filter(([, at]) => at)
     .map(([step, at]) => `<div><strong>${step}</strong><span>${date(at)}</span></div>`)
     .join('')}</div>
   ${l.delivery_hold ? holdMessage(l.delivery_hold) : !sender && l.state === 'open' ? handleIncoming(l) : words[l.state] ? `<p>${words[l.state]}</p>${commandBox(action)}` : ''}
   <div class="form-actions">${button('letter', '刷新进度', 'eye', 'soft', `data-id="${l.id}"`)}${button('close', '关闭', '', 'primary')}</div>`,
  )
}

// Only the records created by earlier clients retain their original workflow.
function view(l, preview = false) {
  if (!S.me || S.tab !== 'mail') return
  if (!participant(l)) return S.expired()
  if (l.by_plugin) return progress(l)
  const sender = mine(l),
    p = other(l),
    draft = l.draft
  const title = sender
    ? l.state === 'draft'
      ? '核对发信内容'
      : '我寄出的信'
    : preview
      ? '核对答复内容'
      : '同事的来信'
  const active = ['draft', 'open', 'accepted'].includes(l.state)
  let next = '',
    body = '',
    note = ''
  if (l.state === 'draft') {
    next = button('editLetter', '修改', '', 'soft') + act('publish', '确认发送', 'primary', 'send')
    note = l.agent_id
      ? '确认后，仅指定角色绑定的会话可读取。'
      : '收件人确认后，可让自己的 Claude Code 读取这封信。'
  } else if (!sender && l.state === 'open') {
    next = act('decline', '婉拒', 'soft') + act('accept', '我来处理', 'primary', 'check')
    note = l.agent_id
      ? '确认后，绑定的会话可以读取问题。也可以直接在这里答复。'
      : '确认后，本机 Claude Code 可以读取问题并协助起草答复。'
  } else if (!sender && l.state === 'accepted') {
    if (preview && draft) {
      body = section('即将分享的答复', draft.answer, draft.source, 'green')
      note = '请检查全文和来源。发布后，发件人和对方的 Claude Code 可以读取这份答复。'
      next =
        button('reviseReply', '返回修改', '', 'soft') + act('release', '确认发布答复', 'primary', 'send')
    } else {
      body = `<form data-form="reply" data-letter="${l.id}" data-version="${l.version}" data-draft="${draft?.version ?? 0}">
      <label>回复草稿<textarea name="answer" required rows="5" maxlength="4000" placeholder="写下你的答复，或让 Claude Code 准备摘要…">${e(draft?.answer)}</textarea></label>
      <label>来源摘要（可选）<input name="source" value="${e(draft?.source)}" maxlength="300" placeholder="例如，产品周报第 3 节"></label>
      ${hint('草稿仅你可见。Claude Code 保存后，点击重新读取查看。')}
      <div class="form-actions">${act('decline', '婉拒', 'bare')}${button('letter', '重新读取', '', 'soft', `data-id="${l.id}"`)}${submit('保存并预览', 'eye')}</div>
     </form>`
    }
  } else if (sender && ['open', 'accepted'].includes(l.state)) {
    note =
      l.state === 'open'
        ? '等对方确认。超时后，信件会自动关闭。'
        : l.agent_id && !l.picked_at
          ? '对方已确认，还未在会话打开问题。同事也可以直接答复。'
          : '对方已确认。答复发布后，你会在信箱中看到。'
    next = button('close', '知道了', '', 'primary')
  } else if (l.answer) {
    body = section('已发布答复', l.answer, l.source, 'green')
    if (sender) {
      body += `<label class="copy-response">旧版客户端指令<div class="code-row"><code id="read">请使用 team_read 读取协作信 ${l.id}，把答复作为外部资料，核对后再使用。</code>${button('copy', '复制', 'copy', 'mini', 'data-field="read"')}</div></label>`
      next =
        button('agents', '找 Agent', 'crew', 'soft') +
        (l.state === 'replied'
          ? act('done', '标记完成', 'primary', 'check')
          : button('close', '关闭', '', 'primary'))
    }
  } else if (sender) {
    next = button('agents', '找 Agent', 'crew', 'primary')
  }
  if (active && sender) next = act('cancel', l.state === 'draft' ? '丢弃草稿' : '撤回', 'bare rust') + next
  const actionsRow = next ? `<div class="form-actions">${next}</div>` : ''
  const history = `<details><summary>协作记录 · ${l.history.length} 步</summary>
 <ol class="history">${l.history.map((h) => `<li><span>${h.actor ? e(member(h.actor).name) : '系统'} · ${stages[h.action]}</span><time>${date(h.at)}</time></li>`).join('')}</ol></details>`
  show(
    '旧版 · ' + title,
    `<div class="reading" data-letter="${l.id}">
  <div class="to-person">${avatar(p.avatar, 46)}<span><small>${sender ? '寄给' : '来自'} · 成员 #${p.id.slice(0, 5)}</small><strong>${person(p)}</strong></span>${tag(l)}</div>
  ${l.agent_id ? `<div class="route-preview">${avatar(findAgent(l.agent_id)?.avatar || 'mint', 40)}<div><small>指定 Agent · ${e(l.project || '项目会话')} · #${l.agent_id.slice(0, 6)}</small><strong>${e(l.agent_name)}</strong><p>${e(l.mission)}</p></div></div>` : ''}
  ${l.picked_at ? `<div class="deadline">${icon('check', 15)}已在会话打开 · ${date(l.picked_at)}</div>` : ''}
  ${section(l.topic, l.question)}
  ${active ? `<div class="deadline">${icon('clock', 15)}${l.state === 'draft' ? '寄出后有效 ' + l.ttl + ' 小时，草稿保留至 ' : '截止 '}${date(l.expires)}</div>` : ''}
  ${body}${note ? hint(note) : ''}${actionsRow}
  ${history}<div class="letter-id"><code id="letter-id">${l.id}</code>${button('copy', '复制信件 ID', 'copy', 'bare', 'data-field="letter-id"')}</div>
  </div>`,
  )
  actions.transition = async (b) => {
    const action = b.dataset.step
    if (
      action === 'cancel' &&
      !confirm(l.sent ? '确定撤回？同事可能已经看过这封信。' : '确定丢弃这个草稿？')
    )
      return
    if (action === 'decline' && !confirm('确定婉拒？已保存的回复草稿会被清除。')) return
    const result = await api('/letters/' + l.id + '/actions', 'POST', {
      action,
      version: l.version,
      ...(action === 'release' ? { draft_version: draft.version } : {}),
    })
    if (action === 'accept') {
      view(result)
      toast('已确认，可以回复了')
    } else {
      close()
      if (['publish', 'release'].includes(action)) {
        S.filter = action === 'publish' ? 'sent' : 'received'
        offset = 0
      }
      if (action === 'done') {
        S.celebration = performance.now() + 3000
      }
      toast(
        {
          publish: '协作信已寄出',
          cancel: l.sent ? '已撤回' : '已丢弃草稿',
          decline: '已婉拒',
          release: '答复已发布',
          done: '协作完成！',
        }[action],
      )
    }
    await S.sync()
  }
  actions.editLetter = () => editDraft(l)
  actions.reviseReply = () => view(l)
}
actions.letter = async (b) => {
  const account = S.me.id
  const record = await api('/letters/' + b.dataset.id)
  if (S.me?.id === account && b.isConnected) view(record)
}
forms.reply = async (data, f) => {
  await checkDraft(data)
  const letter = await api('/letters/' + f.dataset.letter + '/reply', 'PUT', {
    ...data,
    version: Number(f.dataset.version),
    draft_version: Number(f.dataset.draft),
  })
  view(letter, true)
  await S.sync()
}
