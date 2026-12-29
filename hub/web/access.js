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
   [
     '安装 desk 插件，配对后在项目会话里输入 /desk:agent 和职责。不同角色可以分别绑定不同会话。',
     '在自己的 Claude Code 里用 /desk:find 查找专长，再用 /desk:delegate 说明需求。核对本地预览后，亲自输入确认命令。',
     '新问题和答复会提醒原会话。用 /desk:inbox 查收，/desk:reply 答复，/desk:watch off 静音。',
   ][i]
 }</p></div></article>`,
   )
   .join('')}</div>
 ${hint('问答页只显示你参与的未完成问答。团队委派的标题与正文不会在网页展示。触屏处理需在原会话输入 /desk:control on。')}
 <div class="form-actions">${S.me ? button('connect', '连接插件', 'plug', 'primary') : button('close', '明白了', 'check', 'primary')}</div>`,
  )

actions.settings = () => {
  const me = S.me
  const rows = [
    ['workshop', '个人形象', '改名或用 AI 生成头像', 'paint'],
    ['connect', '连接插件', '配对 Claude Code 和 Agent Desk', 'plug'],
    ...(me.admin
      ? [
          ['invite', '邀请成员', '一次生成多份独立邀请', 'add'],
          ['manage', '成员管理', '查看成员和停用账号', 'crew'],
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
    `<p>停用账号会撤销会话和令牌，取消尚未完成的请求，保留已发出的信件记录。</p>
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
const setupCommands = () => {
  const local = ['localhost', '127.0.0.1', '[::1]'].includes(location.hostname)
  const preview = !local && location.protocol !== 'https:'
  const host = preview ? 'http://127.0.0.1:47830' : location.origin
  return `<ol class="setup-list">
   <li>在 Claude Code 中添加团队插件市场。${setupLine('market', '/plugin marketplace add https://github.com/JorgeZY/agent-desk-team-hub.git')}
    <details class="offline-market"><summary>离线安装</summary>
     <p class="small">${preview ? '请在 Hub 主机本地页面或团队 HTTPS 站点下载市场包。' : '<a href="/api/v1/plugin/marketplace.zip" download>下载本地市场包</a>，解压到固定目录。'}将第一条命令中的网址换成解压目录的绝对路径，再按下方步骤安装。</p>
    </details></li>
   <li>安装插件，按提示重新加载。${setupLine('install', '/plugin install desk@agent-desk')}</li>
   <li>${preview ? '当前是局域网预览。请在运行 Hub 的电脑上使用下面的命令。其他电脑需要团队 HTTPS 地址。' : '在自己的电脑上发起配对。'}${setupLine('connectCmd', '/desk:connect ' + host)}</li>
  </ol>
  <p class="small">需要 Node.js 20 或更高版本。在线安装需要 Git。看不到命令时，运行 /reload-plugins 再试。</p>`
}
actions.connect = async () => {
  const tokens = await api('/tokens')
  show(
    '连接插件',
    `
   <section class="link-pane"><div class="link-intro"><div><strong>Claude Code · desk</strong><p>每台电脑配对一次，所有项目都能用。</p></div></div>
   <details ${tokens.some((t) => t.scope === 'plugin') ? '' : 'open'}><summary>安装插件和获取配对码</summary>${setupCommands()}</details></section>
   <form data-form="pair" class="pair-form">
    <label>本机配对码<input name="code" autocomplete="off" autocapitalize="characters" required maxlength="9" placeholder="8 位字母与数字"></label>
    <label class="desk-choice"><input type="checkbox" name="screen"><span><strong>连接我的 Agent Desk</strong><small>在小屏显示待办、送信的同事或 Agent 形象，以及被问的 Agent。</small></span></label>
    <label class="desk-choice topic-choice" hidden><input type="checkbox" name="topics"><span><strong>显示问题标题和 Agent 介绍</strong><small>小屏显示标题、姓名、角色介绍和进度。触屏处理与答复预览需另在原会话开启 /desk:control on。</small></span></label>
    ${hint('只输入自己刚在 Claude Code 里生成的配对码。此电脑将能以你的身份处理团队委派。')}
    <div class="form-actions">${submit('确认配对', 'plug')}</div>
   </form>
   <h3 class="separated">已连接 <span class="total">${tokens.length}</span></h3>
   <div class="plain-list">${
     tokens
       .map(
         (t) => `<div><span><strong>${e(t.label)} · #${t.id.slice(0, 5)}</strong>
    <small>${t.scope === 'screen' ? (t.topics ? '问题标题与 Agent 介绍' : '仅待办摘要') : t.scope === 'legacy' ? '旧版客户端' : '个人插件'} · ${date(t.expires)} 到期</small></span>
    ${t.scope === 'screen' ? button('toggleTopics', t.topics ? '隐藏详情' : '显示详情', '', 'mini', `data-id="${t.id}" data-enabled="${t.topics ? '0' : '1'}"`) : ''}
    ${button('revokeToken', '断开', '', 'mini', `data-id="${t.id}" data-scope="${e(t.scope)}"`)}</div>`,
       )
       .join('') || '<p class="small">还没有已配对的设备。</p>'
   }</div>`,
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
  show(
    '在原电脑完成连接',
    `<p>已授权。回到刚才的 Claude Code 会话，输入下面的命令完成配对。</p>
   ${setupLine('claim', '/desk:connect')}
   <p class="small">完成后，在目标项目中输入 /desk:agent 和你希望角色承担的工作。</p>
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
