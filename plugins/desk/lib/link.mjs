import http from 'node:http'
import https from 'node:https'
import { check, DeskError, configPath, pairPath, linkPath, read, write, forget, now } from './local.mjs'

export function origin(raw) {
  let u
  try {
    u = new URL(raw)
  } catch {
    throw new DeskError('请输入 TeamHub 的完整根地址。')
  }
  check(
    typeof raw === 'string' &&
      !/[\\\s?#]/.test(raw) &&
      !u.username &&
      !u.password &&
      u.pathname === '/' &&
      (u.protocol === 'https:' ||
        (u.protocol === 'http:' && ['127.0.0.1', 'localhost', '[::1]'].includes(u.hostname))),
    '请使用团队 HTTPS 根地址。本机试用可用 http://127.0.0.1:47830。',
  )
  return u.origin
}

function request(url, { token, proof, body, method, timeout = 4300 } = {}) {
  const bytes = body === undefined ? null : Buffer.from(JSON.stringify(body))
  check(!bytes || bytes.length <= 32768, '记录过长，请精简。')
  const headers = { 'X-Desk': '1', Accept: 'application/json' }
  if (token) headers.Authorization = 'Bearer ' + token
  if (proof) headers['X-Desk-Session'] = proof
  if (bytes) {
    headers['Content-Type'] = 'application/json'
    headers['Content-Length'] = bytes.length
  }
  const transport = url.startsWith('https:') ? https : http
  // No redirects, proxies, credentials in query strings or remote error text.
  return new Promise((resolve, reject) => {
    const fail = () => reject(new DeskError('连接失败，请检查服务地址或网络。'))
    const req = transport.request(
      url,
      {
        agent: false,
        method: method || (bytes ? 'POST' : 'GET'),
        headers,
        signal: AbortSignal.timeout(timeout),
      },
      (res) => {
        const parts = []
        let size = 0
        res.on('error', fail)
        res.on('data', (p) => {
          size += p.length
          if (size > 4 * 1024 * 1024) res.destroy()
          else parts.push(p)
        })
        res.on('end', () => {
          if (res.statusCode < 200 || res.statusCode >= 300) {
            const error = new DeskError(
              {
                401: '连接已撤销或到期，请用 /desk:connect 和 Hub 地址重新配对。',
                403: '权限不足，请核对个人连接和原会话。',
                404: '未找到或尚不可读，请检查原会话、配对有效期和 Hub 版本。',
                409: '名片、状态或版本有变化，请重新核对。不要重发旧预览。',
                422: '请检查字段、字数和公开项目别名。',
                429: '操作过于频繁，请稍后再试。',
              }[res.statusCode] || '请求未成功，请检查 Hub 版本与连接。',
            )
            error.status = res.statusCode
            reject(error)
            return
          }
          try {
            resolve(JSON.parse(Buffer.concat(parts).toString('utf8')))
          } catch {
            fail()
          }
        })
      },
    )
    req.on('error', fail)
    req.end(bytes)
  })
}
export function client(config, ctx) {
  const host = origin(config.url)
  check(
    host === config.url &&
      /^plug_[\w-]{43}$/.test(config.token) &&
      /^[a-f0-9]{32}$/.test(config.connection) &&
      /^[a-f0-9]{32}$/.test(config.member),
    '请重新配对。',
  )
  return (route, body, method, timeout) =>
    request(host + '/api/v1/' + route, { body, method, timeout, token: config.token, proof: ctx.proof })
}

export async function connect(input) {
  if (input) {
    const url = origin(input)
    const current = read(configPath)
    if (current) {
      try {
        await request(origin(current.url) + '/api/v1/me', { token: current.token })
        check(false, '本机已配对，请先用 /desk:disconnect 断开当前连接。')
      } catch (e) {
        if (e.status !== 401) throw e
      }
    }
    const grant = await request(url + '/api/v1/pair/start', { body: {} })
    check(
      /^[A-Z2-9]{8}$/.test(grant.code) &&
        /^[\w-]{43}$/.test(grant.claim) &&
        Number.isSafeInteger(grant.expires),
      'Hub 配对响应无效。',
    )
    write(pairPath, { url, claim: grant.claim, expires: grant.expires })
    return {
      site: url,
      pairing_code: grant.code,
      next: '本人登录此地址，在「连接插件」输入上方配对码并确认。5 分钟内回到这里输入 /desk:connect。不要转发配对码。',
    }
  }
  const pending = read(pairPath)
  if (!pending) {
    const active = read(configPath)
    if (active) {
      const me = await request(origin(active.url) + '/api/v1/me', { token: active.token })
      return { paired: true, member: me.name, site: active.url }
    }
    return {
      paired: false,
      next: '输入 /desk:connect 加空格和团队 HTTPS 地址，本机试用可输入 /desk:connect http://127.0.0.1:47830',
    }
  }
  if (pending.expires <= now()) {
    forget(pairPath)
    throw new DeskError('配对码已过期，请重新输入 /desk:connect 加团队地址。')
  }
  const url = origin(pending.url)
  const grant = await request(url + '/api/v1/pair/claim', { body: { claim: pending.claim } })
  if (grant.pending) return { pending: true, next: '请先在 Hub 确认配对，再输入 /desk:connect。' }
  const { token, member, connection, screen } = grant
  check(
    /^[a-f0-9]{32}$/.test(member) &&
      /^[a-f0-9]{32}$/.test(connection) &&
      /^plug_[\w-]{43}$/.test(token) &&
      (screen === undefined || /^screen_[\w-]{43}$/.test(screen)),
    'Hub 配对响应无效。',
  )
  const config = { url, token, member, connection }
  write(configPath, config)
  if (screen) write(linkPath, { url, token: screen })
  else forget(linkPath)
  forget(pairPath)
  return {
    paired: true,
    site: url,
    desk_enabled: !!screen,
    next: '在希望绑定的项目主会话里输入 /desk:agent 加职责描述。',
  }
}

export async function disconnect(api) {
  let revoked = false
  try {
    if (api) {
      await api('plugin/connection', undefined, 'DELETE')
      revoked = true
    }
  } catch (e) {
    revoked = e.status === 401
  }
  forget(configPath)
  forget(linkPath)
  forget(pairPath)
  return {
    local_connection_removed: true,
    revoked,
    next: revoked ? '已断开插件及附属小屏。' : '若 Hub 离线，请稍后在「连接插件」撤销旧授权。',
  }
}

export async function personal() {
  const port = Number(process.env.AGENT_DESK_PORT || 47824)
  check(Number.isInteger(port) && port > 0 && port < 65536, 'Agent Desk 本机端口无效。')
  try {
    const info = await request('http://127.0.0.1:' + port + '/api/v1/personal', { timeout: 850 })
    check(
      info.v === 1 && ['ready', 'unpaired', 'offline', 'revoked'].includes(info.team?.state),
      '版本不符',
    )
    const count = (value) => (Number.isSafeInteger(value) && value >= 0 && value <= 9999 ? value : 0)
    return {
      bridge: true,
      session_mode: process.env.AGENT_DESK_SESSION === 'off'
        ? 'off'
        : info.claude?.mode === 'interaction' ? 'interaction' : 'legacy',
      user_plugin: info.claude?.user_plugin === true,
      claude_history: info.claude?.history === true,
      touch_approvals: process.env.AGENT_DESK_SESSION !== 'off' && info.usb?.interaction === true,
      screen_live: info.usb?.live === true,
      team_display: info.usb?.team === true,
      question_display: info.usb?.feed === true,
      desk_control: info.usb?.control === true,
      agent_descriptions: info.usb?.descriptions === true,
      visitor_portraits: info.usb?.portraits === true,
      question_titles: info.team.topics === true,
      claude_online: count(info.claude?.online),
      claude_waiting: count(info.claude?.waiting),
      team: info.team.state,
      pending: count(info.team.pending),
    }
  } catch {
    return {
      bridge: false,
      next: '未检测到新版 Agent Desk Bridge。请检查本机 Bridge 是否运行，团队协作仍可使用。',
    }
  }
}
