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
  roles,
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
  $('#footer').innerHTML = '<span>AGENT DESK <b>✦</b> TEAM HUB</span><span>仅凭团队邀请加入</span>'
  main.innerHTML = `<section class="access ${register ? 'wide' : ''}">
   <div class="welcome">
    <div class="welcome-title"><span class="eyebrow"><i></i> CLAUDE CODE</span>
     <h1>让 Claude 去串门</h1>
     <p>遇到问题，给懂它的同事写封信。<br>两边的 Claude Code 帮忙找资料、拟答复，<br>最后由你们确认要分享的内容。</p>
    </div>
    <canvas id="sky" data-cover width="380" height="182" aria-label="落日下的团队小镇与三位像素伙伴"></canvas>
    <div class="steps"><span>${icon('pen')}起草</span>${icon('next', 14)}<span>${icon('mail')}接单</span>${icon('next', 14)}<span>${icon('check')}带回答复</span></div>
   </div>
   <div class="entry">
    <span class="eyebrow">${first ? 'FIRST VISIT' : register ? 'NEW NEIGHBOR' : 'WELCOME BACK'}</span>
    <h2>${first ? '建立团队小镇' : register ? '加入团队小镇' : '欢迎回到小镇'}</h2>
    ${first ? `<p class="small">第一个账号将成为管理员。在部署目录运行下面的命令获取一次性建镇码。</p><div class="code-row"><code id="bootstrap">docker compose exec hub python -m hub.manage bootstrap</code>${iconBtn('copy', '复制命令', 'copy', 'data-field="bootstrap"')}</div>` : ''}
    <form data-form="${register ? 'join' : 'login'}">
     ${register ? `<label>${first ? '建镇码' : '邀请码'}<input required type="password" name="code" autocomplete="off" value="${e(code)}" placeholder="${first ? 'setup_…' : 'join_…'}"></label>` : ''}
     <div class="${register ? 'fields' : ''}">${account}${register ? '<label>显示名<input required name="name" maxlength="20" placeholder="同事如何称呼你" autocomplete="nickname"></label>' : ''}</div>
     ${password('password', register ? '设置密码' : '密码', register ? 'new-password' : 'current-password')}
     ${register ? `<fieldset><legend>选择初始 Agent <small>稍后可在工坊自定义</small></legend><div class="choices">${roles.map((p, i) => `<label><input type="radio" name="preset" value="${i}" ${!i ? 'checked' : ''}><span>${avatar(p.avatar, 36)}${p.role}</span></label>`).join('')}</div></fieldset>` : ''}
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
  const { avatar, role, agent, skills } = roles[Number(data.preset)]
  delete data.preset
  const profile = await api('/join', 'POST', { ...data, avatar, role, agent, skills })
  await S.start(profile)
}
forms.login = async (data) => S.start(await api('/login', 'POST', data))

actions.guide = () =>
  show(
    '小镇协作指南',
    `
 <div class="guide">${roles
   .slice(0, 3)
   .map(
     (p, i) =>
       `<article>${avatar(p.avatar, 55)}<div><h3>${['写给一位同事', '由收件人接单', '带回答复'][i]}</h3><p>${
         [
           '例如请产品同事确认哪些功能可以向客户演示。可以手写，也可以请 Claude Code 起草。只有你确认后才会寄出。',
           '对方先看到问题，可以接单或婉拒。接单后，对方才可请自己的 Claude Code 读取这封信，查阅经授权的本地资料。',
           '对方核对回复和来源后发布。你能复制答复、让本机 Claude Code 读取它，或再写一封信请售前排期。',
         ][i]
       }</p></div></article>`,
   )
   .join('')}</div>
 ${hint('同事提供的资料可能有误，请核对来源。小镇不读取本地项目和聊天记录。')}
 <div class="form-actions">${button('close', '明白了', 'check', 'primary')}</div>`,
  )

actions.settings = () => {
  const me = S.me
  const rows = [
    ['workshop', '角色工坊', '更换角色、技能和个人形象', 'paint'],
    ['connect', '连接 Claude Code', '管理个人令牌与会话接入', 'plug'],
    ...(me.admin
      ? [
          ['invite', '邀请成员', '一次生成多份独立邀请', 'add'],
          ['manage', '成员管理', '查看成员和停用账号', 'crew'],
        ]
      : []),
    ['password', '修改密码', '同时注销其他设备并撤销所有令牌', 'lock'],
  ]
  show(
    '小镇设置',
    `
 <div class="person-block">${avatar(me.avatar, 60)}<div><h3>${e(me.name)} ${me.admin ? '<span class="tag">管理员</span>' : ''}</h3><p>@${e(me.handle)} · ${e(me.agent)}</p></div></div>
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
    `<form data-form="password">${password('current', '当前密码')}${password('password', '新密码', 'new-password')}${hint('保存后会撤销全部 Claude Code 令牌，并注销其他设备。')}<div class="form-actions">${submit('确认修改', 'check')}</div></form>`,
    'narrow',
  )
forms.password = async (data) => {
  await api('/password', 'POST', data)
  close()
  toast('密码已修改，请重新配置个人令牌')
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
         `<div>${avatar(p.avatar, 42)}<span><strong>${person(p)}</strong><small>#${p.id.slice(0, 8)} · ${e(p.agent)}</small></span>${button('disable', '停用', '', 'mini', `data-id="${p.id}"`)}</div>`,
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

const setupCommands = () => `<ol class="setup-list">
 <li>在本机拉取 Team Hub 仓库，在项目根目录执行 <code>uv sync --locked --extra client</code></li>
 <li>执行下面的命令，在提示时粘贴个人令牌。<div class="code-row"><code id="config">uv run --locked --extra client python -m client configure ${e(location.origin)}</code>${iconBtn('copy', '复制配置命令', 'copy', 'data-field="config"')}</div></li>
 <li>添加到 Claude Code 的用户级 MCP 配置。用本机仓库的绝对路径替换占位符。<div class="code-row"><code id="mcpCmd">claude mcp add --transport stdio --scope user agent-desk -- uv --directory "项目绝对路径" run --locked --extra client python -m client serve</code>${iconBtn('copy', '复制 MCP 命令', 'copy', 'data-field="mcpCmd"')}</div></li>
 <li>在 Hub 仓库根目录安装本地会话核验。命令会备份并合并用户设置。重新打开 Claude Code 后，在项目中运行 <code>create_agent</code>。<div class="code-row"><code id="hookCmd">uv run --locked --extra client python -m client install-hooks</code>${iconBtn('copy', '复制 Hook 命令', 'copy', 'data-field="hookCmd"')}</div></li>
 </ol>`
actions.connect = async () => {
  const tokens = await api('/tokens')
  show(
    '连接 Claude Code',
    `
 <p>每台电脑使用独立令牌。Claude Code 可以登记项目角色、找人和起草信件。定向委派由绑定会话处理，发送、接单和发布仍需你在网页确认。</p>
 <form class="inline-form" data-form="token"><label>设备名称<input name="label" required maxlength="32" placeholder="例如，办公室电脑"></label>${submit('创建令牌', 'plug')}</form>
 <details><summary>配置本机 MCP</summary>${setupCommands()}</details>
 <h3 class="separated">个人令牌 <span class="total">${tokens.length}</span></h3>
 <div class="plain-list">${tokens.map((t) => `<div><span><strong>${e(t.label)}</strong><small>${date(t.expires)} 到期</small></span>${button('revokeToken', '撤销', '', 'mini', `data-id="${t.id}"`)}</div>`).join('') || '<p class="small">还没有令牌。也可以直接使用网页收发协作信。</p>'}</div>`,
  )
}
forms.token = async (data) => {
  const { token } = await api('/tokens', 'POST', data)
  show(
    '令牌已创建',
    `<p>令牌只显示一次，90 天内有效。请在本机配置，不要发给同事或粘贴进对话。</p>
 <div class="invitations"><label>${e(data.label)}<span><input id="token" type="password" value="${e(token)}" readonly>${iconBtn('copy', '复制令牌', 'copy', 'data-field="token"')}</span></label></div>
 ${setupCommands()}<div class="form-actions">${button('connect', '管理令牌', '', 'soft')}${button('close', '完成', 'check', 'primary')}</div>`,
  )
}
actions.revokeToken = async (b) => {
  await api('/tokens/' + b.dataset.id, 'DELETE')
  await actions.connect()
  toast('令牌已撤销')
}
