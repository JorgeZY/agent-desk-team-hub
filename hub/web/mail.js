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
} from './ui.js'
import { commandBox, findAgent } from './agents.js'

const states = {
  draft: '待发送',
  open: '待接单',
  accepted: '已接单',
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
  accept: '已接单',
  release: '已发布答复',
  done: '已完成',
  decline: '已婉拒',
  cancel: '撤回请求',
  expire: '超过时限',
  disable: '成员已停用',
}
const mine = (l) => l.sender === S.me.id
const other = (l) => member(mine(l) ? l.recipient : l.sender)
const label = (l) =>
  l.state === 'open' && mine(l)
    ? '等对方接单'
    : l.state === 'accepted'
      ? mine(l)
        ? l.agent_id
          ? l.picked_at
            ? '会话已取件'
            : '同事已接单'
          : '等对方答复'
        : '待回复'
      : l.state === 'replied' && mine(l)
        ? '收到答复'
        : states[l.state]
const tag = (l) => `<span class="state ${l.state}">${label(l)}</span>`
const boxes = { pending: '待我处理', received: '收到的', sent: '发出的', all: '全部' }
let offset = 0,
  pageRequest = 0,
  searchTimer
const pageLength = 25
export function row(l, compact = false) {
  const p = other(l)
  return `<button type="button" data-action="letter" data-id="${l.id}" class="mail-row ${compact ? 'compact' : ''}">
 ${avatar((mine(l) && findAgent(l.agent_id)?.avatar) || p.avatar, compact ? 36 : 46)}
 <span class="mail-subject"><strong>${e(l.topic)}</strong><small>${mine(l) ? '给' : '来自'} ${e(p.name)}${l.agent_id ? ' · ' + e(l.agent_name) : ''} · ${age(l.updated)}</small></span>
 ${tag(l)}${compact ? '' : icon('right', 16)}</button>`
}
export function mailPage() {
  main.innerHTML = `<section class="page-heading"><div><span class="eyebrow">ACTIVITY</span><h1>协作动态</h1></div>${button('guide', '协作指南', 'help', 'soft')}</section>
 <div class="mail-tools"><nav class="filters" aria-label="筛选信件">${Object.entries(boxes)
   .map(([k, v]) => button('filter', v, '', 'bare', `data-value="${k}"`))
   .join('')}</nav>
 <label class="search">${icon('search')}<input type="search" id="mail-search" aria-label="搜索信件" placeholder="搜索标题、成员或角色"></label></div>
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
  const q = field.value.trim(),
    seq = ++pageRequest
  const query = new URLSearchParams({ q, limit: pageLength, offset, view: S.filter })
  let result
  try {
    result = await api('/letters?' + query)
  } catch (err) {
    if (seq === pageRequest) fail(err)
    return
  }
  if (seq !== pageRequest || !field.isConnected || !S.me) return
  const found = result.items
  if (offset && !found.length) {
    offset = 0
    return renderMail()
  }
  $$('[data-action=filter]').forEach((b) => b.setAttribute('aria-pressed', b.dataset.value === S.filter))
  $('#letters').innerHTML =
    found.map((l) => row(l)).join('') ||
    `<div class="empty">${studio('chick', 'letter')}<h3>${q ? '没有匹配的信件' : S.filter === 'pending' ? '目前都处理完了' : '这里还没有协作记录'}</h3><p>${q ? '试试同事的名字或标题中的关键词。' : '在项目会话中用 /desk:delegate 发起协作。'}</p>${button('agents', '找 Agent', 'crew', 'soft')}</div>`
  $('#more').innerHTML =
    result.total > pageLength
      ? `<div class="between">
   ${button('newer', '上一页', '', 'soft', offset ? '' : 'disabled')}<small>${offset + 1}–${offset + found.length} / ${result.total}</small>
   ${button('older', '下一页', '', 'soft', result.more ? '' : 'disabled')}</div>`
      : ''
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
actions.allMail = () => {
  S.filter = 'all'
  S.go('mail')
}
actions.mail = () => {
  S.filter = 'all'
  S.go('mail')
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
function progress(l) {
  const peer = other(l),
    sender = mine(l)
  const words = {
    open: sender ? '等待对方在原会话确认接单。' : '在对应项目会话中查看信封、接单或婉拒。',
    accepted: sender ? '对方正在处理。' : '请回到原会话取件，准备答复。',
    replied: sender ? '回到发起委派的会话，查看已发布的答复。' : '答复已发布。',
  }
  const action =
    sender && ['open', 'accepted'].includes(l.state)
      ? '/desk:inbox 进度 ' + l.id
      : (l.state === 'accepted' && !sender) || (l.state === 'replied' && sender)
        ? '/desk:inbox ' + l.id
        : '/desk:inbox 信封 ' + l.id
  const card = findAgent(l.agent_id)
  show(
    '协作动态',
    `<div class="screen sample-room">${studio(card?.avatar || peer.avatar, 'letter')}
   <div><span class="eyebrow">${sender ? '给' : '来自'} ${e(peer.name)}</span><h3>${e(l.agent_name)}</h3>
   <p>${e(l.project || '项目 Agent')}</p></div></div>
   <div class="between"><h3>${e(l.topic)}</h3>${tag(l)}</div>
   <div class="timeline">${[
     ['已发出', l.sent],
     ['已接单', l.accepted],
     ['会话取件', l.picked_at],
     [label(l), !['open', 'accepted'].includes(l.state) ? l.updated : null],
   ]
     .filter(([, at]) => at)
     .map(([step, at]) => `<div><strong>${step}</strong><span>${date(at)}</span></div>`)
     .join('')}</div>
   ${words[l.state] ? `<p>${words[l.state]}</p>${commandBox(action)}` : ''}
   ${hint('这里仅显示进度，任务正文和答复在双方的 Claude Code 会话里查看。')}
   <div class="form-actions">${button('letter', '刷新进度', 'eye', 'soft', `data-id="${l.id}"`)}${button('close', '关闭', '', 'primary')}</div>`,
  )
}

// Only the records created by earlier clients retain their original workflow.
function view(l, preview = false) {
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
      ? '接单后，仅指定角色绑定的会话可读取。'
      : '收件人接单后，可让自己的 Claude Code 读取这封信。'
  } else if (!sender && l.state === 'open') {
    next = act('decline', '婉拒', 'soft') + act('accept', '接单并允许 Claude 读取', 'primary', 'check')
    note = l.agent_id
      ? '旧版委派接单后，可在原客户端读取，也可以在这里手写回复。'
      : '接单只授权读取这封信。你可以手写回复，也可请本机 Claude Code 起草。'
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
        ? '等对方接单。超时后，信件会自动关闭。'
        : l.agent_id && !l.picked_at
          ? '对方已接单，绑定会话还没有取件。同事也可以直接手写答复。'
          : '对方已经接单。答复发布后，你会在信箱中看到。'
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
  ${l.picked_at ? `<div class="deadline">${icon('check', 15)}绑定会话已取件 · ${date(l.picked_at)}</div>` : ''}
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
      toast('已接单，可以手写或交给 Claude Code 起草')
    } else {
      close()
      if (['publish', 'release'].includes(action)) {
        S.flight = performance.now() + 1800
        S.lastPeer = p.id
        S.filter = action === 'publish' ? 'sent' : 'received'
        offset = 0
      }
      if (action === 'done') {
        S.celebration = performance.now() + 3000
        S.lastPeer = p.id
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
actions.letter = async (b) => view(await api('/letters/' + b.dataset.id))
forms.reply = async (data, f) => {
  const letter = await api('/letters/' + f.dataset.letter + '/reply', 'PUT', {
    ...data,
    version: Number(f.dataset.version),
    draft_version: Number(f.dataset.draft),
  })
  view(letter, true)
  await S.sync()
}
