import {
  $,
  S,
  actions,
  api,
  avatar,
  brand,
  button,
  close,
  draw,
  e,
  forms,
  hint,
  icon,
  iconBtn,
  main,
  peers,
  person,
  portraits,
  show,
  submit,
  toast,
  date,
} from './ui.js'

const password = (name, caption, kind = 'current-password') =>
  `<label>${caption}<input type="password" required autocomplete="${kind}" minlength="10" maxlength="128" name="${name}" placeholder="至少 10 位"></label>`
const account = `<label>登录名<input required name="handle" maxlength="32" minlength="2" pattern="[a-zA-Z0-9][a-zA-Z0-9_.\\-]{1,31}" autocomplete="username" placeholder="英文、数字或 . _ -"></label>`

export function access(first = false, join = false, code = '') {
  S.first = first
  const register = first || join
  $('#header').innerHTML = brand() + button('guide', '协作指南', 'help', 'bare')
  main.innerHTML = `<section class="access ${register ? 'wide' : ''}">
   <div class="welcome">
    <div class="welcome-title"><h1>团队小镇</h1><p>带上你的 Agent，来找同事聊聊。</p></div>
    <canvas id="sky" data-cover width="380" height="182" aria-label="落日下的团队小镇与三位像素伙伴"></canvas>
   </div>
   <div class="entry">
    <h2>${first ? '建立团队小镇' : register ? '加入团队小镇' : '欢迎回到小镇'}</h2>
    ${first ? `<p class="small">第一个账号将成为管理员。在部署目录运行下面的命令获取一次性建镇码。</p><div class="code-row"><code id="bootstrap">docker compose exec hub python -m hub.manage bootstrap</code>${iconBtn('copy', '复制命令', 'copy', 'data-field="bootstrap"')}</div>` : ''}
    <form data-form="${register ? 'join' : 'login'}">
     ${register ? `<label>${first ? '建镇码' : '邀请码'}<input required type="password" name="code" autocomplete="off" value="${e(code)}" placeholder="${first ? 'setup_…' : 'join_…'}"></label>` : ''}
     <div class="${register ? 'fields' : ''}">${account}${register ? '<label>显示名<input required name="name" maxlength="20" placeholder="同事如何称呼你" autocomplete="nickname"></label>' : ''}</div>
     ${password('password', register ? '设置密码' : '密码', register ? 'new-password' : 'current-password')}
     ${register ? `<fieldset><legend>选择个人形象 <small>稍后可用 AI 生成</small></legend><div class="choices">${portraits.map((p, i) => `<label><input type="radio" name="preset" value="${i}" ${!i ? 'checked' : ''}><span>${avatar(p.avatar, 36)}${p.name}</span></label>`).join('')}</div></fieldset>` : ''}
     ${submit(first ? '建立小镇' : register ? '加入小镇' : '进入小镇')}
    </form>
    ${first ? '' : `<div class="alternate">${register ? '已有账号？' : '第一次来？'}${button(register ? 'login' : 'join', register ? '登录' : '使用邀请码加入', '', 'link')}</div>`}
   </div>
 </section>`
  draw(true)
}
actions.join = () => access(false, true)
actions.login = () => access()
forms.join = async (data) => {
  const { avatar } = portraits[Number(data.preset)]
  delete data.preset
  const profile = await api('/join', 'POST', { ...data, avatar })
  await S.start(profile)
}
forms.login = async (data) => S.start(await api('/login', 'POST', data))

actions.guide = () =>
  show(
    '小镇协作指南',
    `
 <div class="guide">${portraits
   .slice(0, 3)
   .map(
     (p, i) => `<article>${avatar(p.avatar, 55)}
 <div><h3>${['在项目中创建角色', '找对方的 Agent', '带回答复'][i]}</h3><p>${
   (S.me?.isolated ? [
     '在「连接插件」授权独立审核终端。在项目原会话输入 /hub:agent。',
     '用 /hub:find 查找角色，用 /hub:delegate 发起委派。所有业务正文在独立审核终端输入。',
     '用 /hub:inbox 查看待办。接单、起草和发送都需本人在独立审核终端操作。',
   ] : [
     '安装 hub 插件，配对后在项目会话里输入 /hub:agent 和职责。不同角色可以分别绑定不同会话。',
     '在自己的 Claude Code 里用 /hub:find 查找专长，再用 /hub:delegate 说明需求。核对本地预览后，亲自输入确认命令。',
     '在「问答 → 提醒与交办」打开桌面通知。原会话输入 /hub:control on 后，可在网页或小屏交办，进度同步，答复由你审核后发送。',
   ])[i]
 }</p></div></article>`,
   )
   .join('')}</div>
 ${hint(S.me?.isolated ? '网页只显示进度。勿把内容或授权码写入 Claude Code 命令。' : '问答页只显示你参与的未完成问答，不展示团队委派的标题与正文。网页交办和 /hub:watch 提醒都无需小屏。')}
 <div class="form-actions">${S.me ? button('connect', '连接插件', 'plug', 'primary') : button('close', '明白了', 'check', 'primary')}</div>`,
  )

actions.settings = () => {
  const me = S.me
  const rows = [
    ['workshop', '个人形象', '改名或用 AI 生成头像', 'paint'],
    ['security', '安全与隐私', (me.isolated ? '隔离模式' : '普通模式') + (me.mode_forced ? ' · 管理员强制' : ' · 切换协作模式'), 'lock'],
    ['connect', '连接插件', '配对 Claude Code 和 Agent Desk', 'plug'],
    ['alerts', '提醒与交办', '新委派、答复通知和一键交办', 'bell'],
    ...(me.admin
      ? [
          ['invite', '邀请成员', '一次生成多份独立邀请', 'add'],
          ['manage', '成员管理', '查看成员和停用账号', 'crew'],
          ['modePolicy', '隔离策略', '对全员或指定成员强制隔离', 'lock'],
        ]
      : []),
    ['guide', '协作指南', '创建角色、提问与答复', 'help'],
    ['password', '修改密码', '同时注销其他设备并撤销所有令牌', 'lock'],
  ]
  show(
    '小镇设置',
    `
 <div class="person-block">${avatar(me.avatar, 60)}<div><h3>${e(me.name)} ${me.admin ? '<span class="tag">管理员</span>' : ''}</h3><p>@${e(me.handle)}</p></div></div>
 <div class="options">${rows.map(([id, name, info, symbol]) => `<button type="button" data-action="${id}">${icon(symbol, 21)}<span><strong>${name}</strong><small>${info}</small></span>${icon('right')}</button>`).join('')}</div>
 <div class="form-actions">${button('logout', '退出登录', 'logout', 'soft')}</div>`,
    'narrow',
  )
}
actions.logout = async () => {
  await api('/logout', 'POST')
  S.expired()
}
actions.password = () =>
  show(
    '修改密码',
    `<form data-form="password">${password('current', '当前密码')}${password('password', '新密码', 'new-password')}${hint('保存后会断开插件和小屏，并注销其他设备。')}<div class="form-actions">${submit('确认修改', 'check')}</div></form>`,
    'narrow',
  )
forms.password = async (data) => {
  await api('/password', 'POST', data)
  close()
  toast('密码已修改，请重新配对插件')
  S.connectSocket()
}

actions.invite = async () => {
  const list = await api('/invites')
  show(
    '邀请成员',
    `<p>每个链接仅限一人加入，7 天内有效。请把不同的链接分别私发给同事。</p>
 <form data-form="invite" class="inline-form"><label>邀请人数<input name="count" type="number" min="1" max="20" required value="1"></label>${submit('生成邀请链接', 'add')}</form>
 <section id="created"></section>
 <h3 class="separated">待使用的邀请 <span class="total">${list.length}</span></h3>
 <div class="plain-list">${list.map((i) => `<div><span><strong class="mono">#${i.id.slice(0, 8)}</strong><small>${date(i.expires)} 到期</small></span>${button('revokeInvite', '撤销', '', 'mini', `data-id="${i.id}"`)}</div>`).join('') || '<p class="small">没有待使用的邀请。</p>'}</div>`,
  )
}
forms.invite = async (data) => {
  const list = await api('/invites', 'POST', { count: Number(data.count) })
  const links = list.map((i) => `${location.origin}/#join=${i.code}`)
  show(
    '邀请链接已生成',
    `<p>每个链接仅在这里显示一次。请分别发给 ${links.length} 位成员，${date(list[0].expires)} 前有效。</p>
 <div class="invitations">${links.map((link, i) => `<label>#${list[i].id.slice(0, 8)}<span><input type="text" id="link${i}" readonly value="${e(link)}">${iconBtn('copy', '复制链接', 'copy', `data-field="link${i}"`)}</span></label>`).join('')}</div>
 <div class="form-actions">${button('invite', '管理邀请', '', 'soft')}${button('close', '完成', 'check', 'primary')}</div>`,
  )
}
actions.revokeInvite = async (b) => {
  await api('/invites/' + b.dataset.id, 'DELETE')
  await actions.invite()
  toast('邀请已撤销')
}
actions.manage = () =>
  show(
    '成员管理',
    `<div class="form-actions">${button('modePolicy', '隔离策略', 'lock', 'soft')}</div><p>停用账号会撤销会话和令牌，取消尚未完成的请求，保留已发出的信件记录。</p>
 <div class="plain-list">${
   peers()
     .map(
       (p) =>
         `<div>${avatar(p.avatar, 42)}<span><strong>${person(p)}</strong><small>#${p.id.slice(0, 8)}</small></span>${button('disable', '停用', '', 'mini', `data-id="${p.id}"`)}</div>`,
     )
     .join('') || '<p class="small">暂无其他成员。</p>'
 }</div>`,
  )
actions.disable = (b) => {
  const p = peers().find((p) => p.id === b.dataset.id)
  show(
    '停用成员',
    `<p>将停用 <b>${person(p)} · #${p.id.slice(0, 8)}</b>，撤销访问权限并取消进行中的协作。该账号无法自行恢复。</p><div class="form-actions">${button('manage', '返回', '', 'soft')}${button('disableNow', '确认停用', '', 'danger', `data-id="${p.id}"`)}</div>`,
  )
}
actions.disableNow = async (b) => {
  await api('/members/' + b.dataset.id + '/disable', 'POST')
  await S.sync()
  actions.manage()
  toast('账号已停用')
}

const setupLine = (id, text) =>
  `<div class="code-row"><code id="${id}">${e(text)}</code>${iconBtn('copy', '复制命令', 'copy', `data-field="${id}"`)}</div>`
const setupCommands = (isolated = false) => {
  // Use the public side of any Docker port mapping or reverse proxy.
  const { origin, hostname, protocol } = location
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(hostname)
  const canDownload = local || protocol === 'https:'
  const instruction = local ? '在运行小镇的电脑上发起配对。' : '在自己的电脑上发起配对。'
  return `<ol class="setup-list">
   <li>在 Claude Code 中添加 Agent Team Hub 市场。${setupLine('market', '/plugin marketplace add https://github.com/JorgeZY/agent-desk-team-hub.git')}
    <details class="offline-market"><summary>离线安装</summary>
     <p class="small">${canDownload ? '<a href="/api/v1/plugin/marketplace.zip" download>下载 Agent Team Hub 市场包</a>，解压到固定目录。' : '请在 Hub 主机本地页面或团队 HTTPS 站点下载市场包。'}将第一条命令中的网址换成解压目录的绝对路径，再按下方步骤安装。</p>
    </details></li>
   <li>安装 hub 插件，按提示重新加载。${setupLine('install', '/plugin install hub@agent-team-hub')}</li>
   <li>${isolated ? '在本机打开独立审核终端，用它发起配对。' : instruction + setupLine('connectCmd', '/hub:connect ' + origin)}</li>
  </ol>
  <p class="small">需要 Node.js 20 或更高版本。在线安装需要 Git。看不到命令时，运行 /reload-plugins 再试。</p>`
}
const connections = (tokens) => `<h3 class="separated">已连接 <span class="total">${tokens.length}</span></h3>
   <div class="plain-list">${
     tokens
       .map(
         (t) => `<div><span><strong>${e(t.label)} · #${t.id.slice(0, 8)}</strong>
    <small>${t.scope === 'screen' ? (t.topics ? '问题标题与 Agent 介绍' : '仅待办摘要') : t.scope === 'legacy' ? '旧版客户端' : '个人插件'} · ${date(t.expires)} 到期</small></span>
    ${t.scope === 'screen' && (!S.me?.isolated || t.topics) ? button('toggleTopics', t.topics ? '隐藏详情' : '显示详情', '', 'mini', `data-id="${t.id}" data-enabled="${t.topics ? '0' : '1'}"`) : ''}
    ${button('revokeToken', '断开', '', 'mini', `data-id="${t.id}" data-scope="${e(t.scope)}"`)}</div>`,
       )
       .join('') || '<p class="small">还没有已配对的设备。</p>'
   }</div>`

const cutoverSummary = (info) => `
  <details class="offline-market" ${info.draining || info.screens ? 'open' : ''}>
    <summary>切换检查 · 未完成问答 ${info.open} 条 · 小屏详情许可 ${info.screens} 个</summary>
    <p class="small">${info.draining ? '已暂停新投递。请在原配置处理存量问答，或由发件人撤回后重新委派。' : '切换后仍由原会话负责，已进入会话的历史不会清除。受隔离保护的信件需要在隔离模式下处理。'}</p>
    ${info.screens ? '<p class="small">隔离模式停用小屏详情。请在下方核对并撤销原有许可。</p>' : ''}
    ${info.mixed ? '<p class="http-warning">支持跨模式收发。普通端可能将问答交给模型并保存到会话历史。</p>' : ''}
    <ul>${info.roles.map((r) => `<li>${e(r.name)} · ${r.isolated ? '隔离' : '普通'} · ${r.receiving ? '可收件' : '停收'}</li>`).join('')}</ul>
  </details>`

function isolatedConnect(tokens, warning, info) {
  const paired = tokens.some((t) => t.scope === 'plugin')
  const code = '<input name="code" required autocomplete="off" autocapitalize="characters" maxlength="9" placeholder="8 位字母与数字">'
  show(
    '连接插件 · 独立审核',
    `<section class="link-pane">
      ${warning}
      <div class="between"><strong>隔离模式</strong>${button('security', '安全与隐私', 'lock', 'mini')}</div>
      <p>已配对的 hub 插件可直接使用，无需重装或重新配对。</p>
      <details ${paired ? '' : 'open'}><summary>首次安装 hub 插件</summary>${setupCommands(true)}</details>
      <h3 class="separated">打开独立审核终端</h3>
      <p class="small">在已安装的 hub 插件目录下另开一个本机终端，运行</p>
      ${setupLine('reviewCmd', 'node ./bin/review.mjs')}
      <p class="small">离线市场包的插件目录是 <code>plugins/hub</code>。首次使用时输入 ${e(location.origin)}，在下方完成配对。每次打开审核终端都需要单独授权。</p>
      ${hint('仅在独立审核终端输入问题、答复和项目摘录。请勿在 Claude Code 命令里附加正文或授权码。')}
      ${cutoverSummary(info)}
    </section>
    <details ${tokens.some((t) => t.scope === 'plugin') ? '' : 'open'}><summary>首次配对</summary>
      <form data-form="pair" class="pair-form"><label>本机配对码${code}</label>
        ${hint('仅建立本机连接。每次打开审核终端需要另行授权。')}
        <div class="form-actions">${submit('确认首次配对', 'plug')}</div>
      </form>
    </details>
    <h3 class="separated">授权审核终端</h3>
    <form data-form="inspectReview" class="pair-form"><label>审核码${code}</label>
      ${hint('只输入自己刚在独立审核终端看到的审核码。下一步请核对目标连接。')}
      <div class="form-actions">${submit('核对连接和权限')}</div>
    </form>
    ${connections(tokens)}`,
  )
}

forms.inspectReview = async (data) => {
  const account = S.me.id
  const code = data.code.trim().replace(/[- ]/g, '').toUpperCase()
  if (!/^[A-Z2-9]{8}$/.test(code)) throw Error('请核对 8 位审核码。')
  const info = await api('/isolation/inspect', 'POST', { code })
  if (!S.me?.isolated || S.me.id !== account || info.purpose !== 'review') return
  show(
    '核对审核权限',
    `<p><strong>${e(info.label)} · #${e(info.connection.slice(0, 8))}</strong></p>
    <p>连接创建于 ${date(info.created)}。请核对终端上的连接编号。</p>
    <p>允许该终端管理角色，读取绑定的信件，并在你确认后委派或发布答复。最迟于 ${date(info.until)} 到期，最长 8 小时。</p>
    ${hint('退出本次网页登录或在「连接插件」断开该连接即可撤销权限。')}
    <form data-form="approveReview">
      <input type="hidden" name="connection" value="${e(info.connection)}">
      <input type="hidden" name="code" value="${e(code)}">
      <div class="form-actions">${button('connect', '取消', '', 'soft')}${submit('授权此审核终端', 'check')}</div>
    </form>`,
    'narrow',
  )
}
forms.approveReview = async ({ connection, code }) => {
  await api('/isolation/approve', 'POST', { connection, code, purpose: 'review' })
  show('审核已授权', '<p>回到独立审核终端按回车。就绪后，在原会话输入 /hub:inbox 查看待办。</p>', 'narrow')
}

actions.connect = async () => {
  const account = S.me.id
  const [tokens, info] = await Promise.all([api('/tokens'), api('/isolation/transition')])
  if (S.me?.id !== account) return
  if (info.isolated !== S.me.isolated) await S.sync()
  if (S.me?.id !== account || info.isolated !== S.me.isolated) return
  const paired = tokens.some((t) => t.scope === 'plugin')
  const migration = paired
    ? '<p class="small">如果这台电脑已用旧版插件配对，请按<a href="https://github.com/JorgeZY/agent-desk-team-hub/blob/main/docs/CLAUDE_CODE.md#更新插件" target="_blank" rel="noreferrer">迁移指南</a>升级到 hub，保留原配对。下方步骤用于首次安装。</p>'
    : ''
  const warning =
    location.protocol === 'http:'
      ? '<p class="http-warning" role="note"><strong>HTTP 明文传输。</strong>配对码、令牌和问答可能泄露。仅限可信网络，推荐 HTTPS。</p>'
      : ''
  if (info.isolated) return isolatedConnect(tokens, warning, info)
  show(
    '连接插件',
    `
   <section class="link-pane"><div class="link-intro"><div><strong>Claude Code · hub</strong><p>每台电脑配对一次，所有项目都能用。</p>${warning}</div></div>
   <div class="between"><strong>普通模式</strong>${button('security', '安全与隐私', 'lock', 'mini')}</div>
   ${info.draining ? cutoverSummary(info) : ''}
   <details ${paired ? '' : 'open'}><summary>安装插件和获取配对码</summary>${migration}${setupCommands()}</details></section>
   <form data-form="pair" class="pair-form">
    <label>本机配对码<input name="code" autocomplete="off" autocapitalize="characters" required maxlength="9" placeholder="8 位字母与数字"></label>
    <label class="desk-choice"><input type="checkbox" name="screen"><span><strong>连接我的 Agent Desk</strong><small>在小屏显示待办、送信的同事或 Agent 形象，以及被问的 Agent。</small></span></label>
    <label class="desk-choice topic-choice" hidden><input type="checkbox" name="topics"><span><strong>显示问题标题和 Agent 介绍</strong><small>小屏显示标题、姓名、角色介绍和进度。触屏处理与答复预览需另在原会话开启 /hub:control on。</small></span></label>
    ${hint('只输入自己刚在 Claude Code 里生成的配对码。此电脑将能以你的身份处理团队委派。')}
    <div class="form-actions">${submit('确认配对', 'plug')}</div>
   </form>
   ${connections(tokens)}`,
  )
  const screen = $('#modal [name=screen]')
  screen.onchange = () => {
    $('.topic-choice').hidden = !screen.checked
    if (!screen.checked) $('#modal [name=topics]').checked = false
  }
}
actions.toggleTopics = async (b) => {
  const enabled = b.dataset.enabled === '1'
  if (enabled && !confirm('允许这台 Agent Desk 显示我收发的问题标题、对方姓名、Agent 和公开介绍及进度？'))
    return
  await api('/tokens/' + b.dataset.id + '/topics', 'PUT', { enabled })
  await actions.connect()
  toast(enabled ? '已允许显示提问记录' : '已隐藏详情，下次同步生效')
}
forms.pair = async (data) => {
  const code = data.code.trim().replace(/[- ]/g, '').toUpperCase()
  if (!/^[A-Z2-9]{8}$/.test(code)) throw Error('请核对 8 位配对码。')
  await api('/pair/approve', 'POST', {
    code,
    with_desk: data.screen === 'on',
    with_topics: data.topics === 'on',
  })
  if (S.me?.isolated) {
    show(
      '首次配对已批准',
      `<p>请回到独立审核终端按回车，再申请审核授权。</p>
       <div class="form-actions">${button('connect', '授权审核终端', 'plug', 'primary')}</div>`,
      'narrow',
    )
    return
  }
  show(
    '在原电脑完成连接',
    `<p>已授权。回到刚才的 Claude Code 会话，输入下面的命令完成配对。</p>
   ${setupLine('claim', '/hub:connect')}
   <p class="small">完成后，在目标项目中输入 /hub:agent 和你希望角色承担的工作。</p>
   <div class="form-actions">${button('connect', '查看已连接设备', 'plug', 'primary')}</div>`,
    'narrow',
  )
}
actions.revokeToken = async (b) => {
  if (!confirm(b.dataset.scope === 'plugin' ? '断开这台电脑及其关联的小屏？' : '断开这个连接？')) return
  await api('/tokens/' + b.dataset.id, 'DELETE')
  await actions.connect()
  toast('连接已断开')
}
