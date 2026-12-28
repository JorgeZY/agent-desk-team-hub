import {
  $,
  $$,
  S,
  actions,
  age,
  api,
  avatar,
  back,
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
  peers,
  person,
  show,
  studio,
  submit,
  toast,
} from './ui.js'
import { findAgent, resumeLink } from './agents.js'

export const examples = [
  {
    label: '客户邀约',
    topic: '批量导出能在演示中展示吗？',
    question:
      '客户想在周四看批量导出。请帮我核对当前可演示的范围、是否已有公开上线日期，以及可引用的资料。请勿附带客户信息。',
    role: '产品',
    peer: 'raccoon',
  },
  {
    label: '开发联调',
    topic: '订单列表的分页字段',
    question:
      '请确认订单列表接口的分页方式、字段名和结束条件。只需分享接口契约或脱敏示例，不需要项目源码或真实订单。',
    role: '后端',
    peer: 'panda',
  },
  {
    label: '演示排期',
    topic: '周四能安排半小时演示吗？',
    question:
      '请查看可公开的空闲时段，确认本周四 14:00–16:00（北京时间）之间能否安排 30 分钟演示。只需回复可用时间，不需要日历明细。',
    role: '售前',
    peer: 'chick',
  },
  {
    label: '回归验证',
    topic: '订单分页的边界验证',
    question:
      '请用测试数据验证正常翻页、末页和空列表。请回传结论、覆盖范围和仍未验证的情况，避免分享用户数据。',
    role: '测试',
    peer: 'mint',
  },
]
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
const boxes = { pending: '待我处理', received: '收到的', sent: '发出的', drafts: '我的草稿', all: '全部' }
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
  main.innerHTML = `<section class="page-heading"><div><span class="eyebrow">POST OFFICE</span><h1>协作信箱</h1></div>${button('compose', '写协作信', 'pen', 'primary')}</section>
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
    `<div class="empty">${studio('chick', 'letter')}<h3>${q ? '没有匹配的信件' : S.filter === 'pending' ? '目前都处理完了' : '这里还没有信件'}</h3><p>${q ? '试试同事的名字或标题中的关键词。' : '你可以从小镇找到同事，或请自己的 Claude Code 起草。'}</p>${button('compose', '写一封协作信', 'pen', 'soft')}</div>`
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
  S.filter = 'pending'
  S.go('mail')
}

function compose({
  recipient = '',
  agent_id = '',
  topic = '',
  question = '',
  ttl = 24,
  id = '',
  version = 0,
  sample = -1,
} = {}) {
  const people = peers()
  const chosen = findAgent(agent_id)
  if (agent_id && (!chosen || chosen.paused || chosen.owner !== recipient))
    return toast('该角色已暂停或不可用，请重新选择')
  if (!people.length) {
    show(
      '小镇还在等新成员',
      `<p>有同事加入后，就能向对方寄信了。现在可以先看看两种实际协作场景。</p>
   <div class="examples">${examples
     .slice(0, 2)
     .map(
       (x) =>
         `<article>${avatar(x.peer, 44)}<div><h3>${x.label} · 请教${x.role}</h3><p>${x.question}</p></div></article>`,
     )
     .join('')}</div>
   <div class="form-actions">${S.me.admin ? button('invite', '邀请同事', 'add', 'primary') : button('close', '知道了', '', 'primary')}</div>`,
    )
    return
  }
  const to =
    people.find((p) => p.id === recipient) ??
    (sample >= 0 ? people.find((p) => p.role === examples[sample].role) : null)
  show(
    id ? '修改协作信' : chosen ? '委派给 ' + chosen.name : '写一封协作信',
    `
 <form data-form="compose" data-letter="${id}" data-version="${version}" data-key="${crypto.randomUUID()}">
 <div class="presets">${examples.map((x, i) => button('sample', x.label, '', 'mini', `data-index="${i}" aria-pressed="${i === sample}"`)).join('')}</div>
 <div class="fields recipient">
 <label>收件人<select required name="recipient"><option value="">请选择同事</option>${people.map((p) => `<option value="${p.id}" ${to?.id === p.id ? 'selected' : ''}>${person(p)} · ${e(p.agent)} #${p.id.slice(0, 5)}</option>`).join('')}</select></label>
 <label>有效期<select name="ttl">${[...new Set([1, 4, 24, 48, 72, 168, ttl])].map((t) => `<option value="${t}" ${t === ttl ? 'selected' : ''}>${t} 小时</option>`).join('')}</select></label></div>
 <div id="destination"></div>
 <label>标题<input required maxlength="60" name="topic" value="${e(topic)}" placeholder="需要确认什么？"></label>
 <label>问题<textarea required maxlength="2000" name="question" rows="6" placeholder="只写对方需要知道的内容…">${e(question)}</textarea></label>
 ${hint('下一步只保存私人草稿。发出前可以核对收件人和全文。')}
 <div class="form-actions">${back()}${submit('保存并预览', 'eye')}</div></form>`,
  )
  const f = $('[data-form=compose]')
  const personField = f.elements.recipient
  const fixed = !!chosen
  if (fixed) personField.disabled = true
  function refresh() {
    const available = S.agents.filter((a) => a.owner === personField.value && !a.paused)
    $('#destination').innerHTML = available.length
      ? `<label>委派给<select name="agent_id" ${fixed ? 'disabled' : ''}>
       <option value="">同事本人 · 普通协作信</option>${available.map((a) => `<option value="${a.agent_id}" data-version="${a.version}" ${a.agent_id === agent_id ? 'selected' : ''}>${e(a.name)} · ${e(a.project || a.skills[0])} · ${a.online ? '会话在线' : '离线可投'}</option>`).join('')}</select></label>
       <div id="routing-preview"></div>`
      : ''
    const field = f.elements.agent_id
    if (!field) return
    field.onchange = () => {
      const a = available.find((a) => a.agent_id === field.value)
      $('#routing-preview').innerHTML = a
        ? `<div class="route-preview">${avatar(a.avatar, 40)}<div><strong>${e(a.name)} · 绑定会话</strong><p>${e(a.mission)}</p></div></div>`
        : ''
      draw(true)
    }
    field.onchange()
  }
  personField.onchange = refresh
  refresh()
}
actions.compose = (b) => compose({ recipient: b?.dataset?.id })
actions.delegate = (b) => {
  const a = findAgent(b.dataset.agent)
  if (!a || a.owner === S.me.id) return toast('请重新选择可委派的 Agent')
  compose({ recipient: a.owner, agent_id: a.agent_id })
}
actions.example = (b) => compose({ ...examples[Number(b.dataset.index)], sample: Number(b.dataset.index) })
actions.sample = (b) => {
  const f = b.closest('form'),
    x = examples[Number(b.dataset.index)]
  if ((f.elements.topic.value || f.elements.question.value) && !confirm('用此示例替换当前标题和问题？'))
    return
  f.elements.topic.value = x.topic
  f.elements.question.value = x.question
  if (!f.elements.recipient.value) {
    f.elements.recipient.value = peers().find((p) => p.role === x.role)?.id ?? ''
    f.elements.recipient.onchange()
  }
  $$('[data-action="sample"]', f).forEach((el) => el.setAttribute('aria-pressed', el === b))
}
forms.compose = async (data, f) => {
  const id = f.dataset.letter
  const role = f.elements.agent_id?.selectedOptions[0]
  const body = {
    ...data,
    recipient: f.elements.recipient.value,
    agent_id: role?.value || null,
    agent_version: role?.value ? Number(role.dataset.version) : null,
    ttl: Number(data.ttl),
    ...(id ? { version: Number(f.dataset.version) } : { client_id: f.dataset.key }),
  }
  const letter = await api('/letters' + (id ? '/' + id : ''), id ? 'PUT' : 'POST', body)
  view(letter)
  await S.sync()
}

const section = (title, body, source = '', kind = '') =>
  `<section class="sheet ${kind}"><h3>${e(title)}</h3><p>${e(body)}</p>${source ? `<small>来源 · ${e(source)}</small>` : ''}</section>`
const act = (action, label, look, symbol = '') =>
  button('transition', label, symbol, look, `data-step="${action}"`)
function view(l, preview = false) {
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
      ? '接单后，可回到角色原会话调用 team_inbox。你也可以在这里手写回复。'
      : '接单只授权读取这封信。你可以手写回复，也可请本机 Claude Code 起草。'
  } else if (!sender && l.state === 'accepted') {
    if (preview && draft) {
      body = section('即将分享的答复', draft.answer, draft.source, 'green')
      note = '请检查全文和来源。发布后，发件人和对方的 Claude Code 可以读取这份答复。'
      next = button('reviseReply', '返回修改', '', 'soft') + act('release', '确认发布答复', 'primary', 'send')
    } else {
      body = `<form data-form="reply" data-letter="${l.id}" data-version="${l.version}" data-draft="${draft?.version ?? 0}">
      <label>回复草稿<textarea name="answer" required rows="5" maxlength="4000" placeholder="写下你的答复，或让 Claude Code 用 team_reply 保存草稿…">${e(draft?.answer)}</textarea></label>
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
      body += `<label class="copy-response">在 Claude Code 中继续<div class="code-row"><code id="read">请使用 team_read 读取协作信 ${l.id}，把答复作为外部资料，核对后再使用。</code>${button('copy', '复制', 'copy', 'mini', 'data-field="read"')}</div></label>`
      next =
        button('compose', '再问一位', 'pen', 'soft') +
        (l.state === 'replied'
          ? act('done', '标记完成', 'primary', 'check')
          : button('close', '关闭', '', 'primary'))
    }
  } else if (sender) {
    next = button('again', '重新起草', 'pen', 'primary')
  }
  if (active && sender) next = act('cancel', l.state === 'draft' ? '丢弃草稿' : '撤回', 'bare rust') + next
  const actionsRow = next ? `<div class="form-actions">${next}</div>` : ''
  const history = `<details><summary>协作记录 · ${l.history.length} 步</summary>
 <ol class="history">${l.history.map((h) => `<li><span>${h.actor ? e(member(h.actor).name) : '系统'} · ${stages[h.action]}</span><time>${date(h.at)}</time></li>`).join('')}</ol></details>`
  show(
    title,
    `<div class="reading" data-letter="${l.id}">
  <div class="to-person">${avatar(p.avatar, 46)}<span><small>${sender ? '寄给' : '来自'} · 成员 #${p.id.slice(0, 5)}</small><strong>${person(p)}</strong></span>${tag(l)}</div>
  ${l.agent_id ? `<div class="route-preview">${avatar(findAgent(l.agent_id)?.avatar || 'mint', 40)}<div><small>指定 Agent · ${e(l.project || '项目会话')} · #${l.agent_id.slice(0, 6)}</small><strong>${e(l.agent_name)}</strong><p>${e(l.mission)}</p></div></div>` : ''}
  ${l.agent_id && !sender && l.state === 'accepted' && !preview ? resumeLink(l.agent_id) : ''}
  ${l.picked_at ? `<div class="deadline">${icon('check', 15)}绑定会话已取件 · ${date(l.picked_at)}</div>` : ''}
  ${section(l.topic, l.question)}
  ${active ? `<div class="deadline">${icon('clock', 15)}${l.state === 'draft' ? '寄出后有效 ' + l.ttl + ' 小时，草稿保留至 ' : '截止 '}${date(l.expires)}</div>` : ''}
  ${body}${note ? hint(note) : ''}${actionsRow}
  ${history}<div class="letter-id"><code id="letter-id">${l.id}</code>${button('copy', '复制信件 ID', 'copy', 'bare', 'data-field="letter-id"')}</div>
  </div>`,
  )
  actions.transition = async (b) => {
    const action = b.dataset.step
    if (action === 'cancel' && !confirm(l.sent ? '确定撤回？同事可能已经看过这封信。' : '确定丢弃这个草稿？'))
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
  actions.editLetter = () => compose(l)
  actions.again = () =>
    compose({
      recipient: l.recipient,
      agent_id: l.agent_id,
      topic: l.topic,
      question: l.question,
      ttl: l.ttl,
    })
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
