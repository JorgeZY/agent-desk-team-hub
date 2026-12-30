import { $, S, actions, api, button, e, hint, icon, modal, show, toast } from './ui.js'

const modeName = (mode) => mode === 'isolated' ? '隔离模式' : '普通模式'
const lockedBy = (info) =>
  [info.deployment_forced && '部署策略', info.team_forced && '全员策略', info.member_forced && '个人强制策略']
    .filter(Boolean).join('、')
const warning = (info) => info.mixed
  ? '两种模式之间可以互相委派。发给普通模式的内容可能进入对方的模型和会话历史。'
  : '当前部署只允许同模式之间委派。'
const changeNote = '切换后保留配对和角色绑定。旧的发送确认、排队交办和审核授权会失效。已在会话中读过的内容不会被清除。'
const confirmButtons = (back, label, attrs) =>
  `<div class="form-actions">${button(back, '返回', '', 'soft')}${button('saveMode', label, 'check', 'primary', attrs)}</div>`

function choice(info, mode, symbol, description) {
  const active = info.mode === mode
  const tag = active ? `<span class="mode-current">${icon('check', 15)}正在使用</span>` : ''
  return `<section class="mode-choice ${active ? 'selected' : ''}">
    <div class="mode-name">${icon(symbol, 20)}<strong>${modeName(mode)}</strong>${tag}</div>
    <p>${description}</p>
    ${!active && !info.forced ? button('chooseMode', '切换到' + modeName(mode), 'next', 'mini',
      `data-mode="${mode}" data-rev="${info.revision}" data-team="${info.team_revision}"`) : ''}
    ${active && mode === 'isolated' ? button('connect', '打开审核授权', 'plug', 'mini') : ''}
  </section>`
}

// An administrator can change one requirement while another stays active.
// Refresh open panels on Hub notifications even if the effective mode is unchanged.
const revision = (info) => [info.team_revision, info.revision, info.epoch].join('/')
const policyRevision = ({ team, members }) =>
  [team.revision, ...members.map((m) => [m.member, m.name, revision(m)])]

export async function refreshSecurity() {
  const panel = $('#modal .mode-panel, #modal .mode-members')
  if (!panel) return
  const personal = panel.classList.contains('mode-panel')
  const data = await api(personal ? '/security/mode' : '/security/policies')
  if (!panel.isConnected) return
  const version = personal ? revision(data) : JSON.stringify(policyRevision(data))
  if (panel.dataset.version === version) return
  const top = modal.scrollTop
  if (personal) showPersonal(data)
  else showPolicies(data)
  modal.scrollTop = top
}

actions.security = async () => showPersonal(await api('/security/mode'))
function showPersonal(info) {
  if (info.member !== S.me?.id) return S.expired()
  show(
    '安全与隐私',
    `<div class="mode-panel" data-version="${revision(info)}">
      <p>协作模式适用于你所有的项目和设备。日常 Claude Code 开发照常使用。</p>
      ${info.forced ? hint(`${lockedBy(info)}要求使用隔离模式。解除强制后恢复你的${modeName(info.preference)}。`) : ''}
      ${choice(info, 'ordinary', 'mail', '可在网页或小屏交办，默认在本机阅读终端看信。提问和答复经敏感信息检查和本人确认后发送。')}
      ${choice(info, 'isolated', 'lock', '原会话只接收状态。请在独立审核终端阅读、编辑和确认。可选用经你批准的项目摘录起草答复。')}
      ${hint(warning(info))}
    </div>
    <div class="form-actions">${button('settings', '返回设置', '', 'soft')}${S.me.admin ? button('modePolicy', '隔离策略', 'crew') : ''}</div>`,
  )
}

actions.chooseMode = async (b) => {
  const info = await api('/security/mode')
  if (info.member !== S.me?.id) return S.expired()
  const { mode, rev, team } = b.dataset
  if (info.forced || info.revision !== +rev || info.team_revision !== +team) {
    await actions.security()
    return toast('安全设置已更新，请重新核对。')
  }
  const upgrade = mode === 'isolated'
  show(
    '切换到' + modeName(mode),
    `<p>${changeNote}</p>
    <p>还有 <strong>${info.pending}</strong> 封进行中的信件。${upgrade
      ? '它们将转入隔离处理，小屏详情许可将关闭。请在独立审核终端申请授权。'
      : '受隔离保护的信件会暂停，切回隔离后可继续。新委派使用普通模式。'}</p>
    ${hint(warning(info))}
    ${confirmButtons('security', '确认切换', `data-member="${e(info.member)}" data-mode="${mode}" data-rev="${rev}" data-team="${team}"`)}`,
    'narrow',
  )
}

function policyButton(policy) {
  const member = policy.member
  const forced = member ? policy.member_forced : policy.forced
  return button('confirmPolicy', forced ? '解除强制' : '强制隔离', forced ? '' : 'lock',
    member ? 'mini' : 'soft',
    `data-rev="${policy.revision}" data-force="${forced ? 0 : 1}"` +
      (member ? ` data-member="${e(member)}" data-team="${policy.team_revision}" data-name="${e(policy.name)} @${e(policy.handle)}"` : ''))
}

actions.modePolicy = async () => showPolicies(await api('/security/policies'))
function showPolicies({ team, members }) {
  if (!S.me?.admin) return
  show(
    '隔离策略',
    `<section class="mode-choice ${team.forced ? 'selected' : ''}">
      <div class="mode-name">${icon('crew', 20)}<strong>全员强制隔离${team.forced ? '已开启' : '已关闭'}</strong></div>
      <p>包括管理员和今后加入的成员。解除全员强制后，个人强制策略继续生效。</p>
      ${policyButton(team)}
    </section>
    <h3 class="separated">按成员设置 <span class="total">${members.length}</span></h3>
    <div class="plain-list mode-members" data-version="${e(JSON.stringify(policyRevision({ team, members })))}">${members.map((m) => `<div>
      <span><strong>${e(m.name)}${m.member === S.me.id ? '（我）' : ''}</strong>
        <small>@${e(m.handle)} · ${modeName(m.mode)} · ${m.member_forced ? '个人强制' : m.forced ? lockedBy(m) : '自主选择'}</small></span>
      ${m.deployment_forced ? '' : policyButton(m)}
    </div>`).join('')}</div>
    <div class="form-actions">${button('settings', '返回设置', '', 'soft')}</div>`,
  )
}

actions.confirmPolicy = (b) => {
  const { member, team, name, rev, force } = b.dataset
  const label = force === '1' ? '强制隔离' : '解除强制'
  show(
    label,
    `<p>将为 <strong>${member ? e(name) : '全体成员（包括管理员和新成员）'}</strong> ${label}。</p>
     <p>${force === '1'
       ? '受影响的成员将无法切回普通模式，进行中的委派转入隔离处理。'
       : '保留其他强制策略。没有其他限制的成员恢复原选择，受保护的信件仍需在隔离模式处理。'}</p>
     ${hint(changeNote)}
     ${confirmButtons('modePolicy', '确认' + label, `data-rev="${rev}" data-force="${force}"` +
       (member ? ` data-member="${e(member)}" data-team="${team}"` : ''))}`,
    'narrow',
  )
}

actions.saveMode = async (b) => {
  const { mode, member, team, rev, force } = b.dataset
  const reload = mode ? actions.security : actions.modePolicy
  const path = mode ? '/security/mode' : '/security/policies' + (member ? '/' + member : '')
  const body = mode ? { mode, member } : { forced: force === '1' }
  if (team) body.team_revision = +team
  body.revision = +rev
  try {
    await api(path, 'PUT', body)
  } catch (err) {
    if ([403, 409].includes(err.status) && b.isConnected) await reload()
    throw err
  }
  await S.sync()
  if (b.isConnected) await reload()
  toast(mode ? '已切换到' + modeName(mode) : '隔离策略已更新')
}
