// Run in a separate local terminal, never as a Claude tool, shell pipeline
// or automatic hook. No stdin transcript, command-line secret or model log.
import { createInterface } from 'node:readline/promises'
import { check, configPath, nonce, now, read } from '../lib/local.mjs'
import { connect, liveMode } from '../lib/link.mjs'
import { listen } from './channel.mjs'
import { configured } from './openrouter.mjs'
import { authorize, handle } from './broker.mjs'

function display(label, value) {
  // Never render incoming text as terminal/control sequences or markdown.
  const safe = value === undefined ? '' : JSON.stringify(value, null, 2)
    .replace(/[\u007f-\u009f\p{Cf}\u2028\u2029]/gu, (ch) => '\\u{' + ch.codePointAt(0).toString(16) + '}')
  process.stdout.write('\n' + label + '\n' + safe + '\n')
}

function terminal(input, signal) {
  const ask = async (question) => {
    signal.throwIfAborted()
    const reply = await input.question(question + ' › ', { signal })
    signal.throwIfAborted()
    return reply.trim()
  }
  return {
    show: display,
    ask,
    async confirm(label, data, editable = false) {
      display(label, data)
      const challenge = nonce(4)
      const answer = await ask((editable ? '改稿输入 edit，' : '') +
        '放弃按回车，确认请输入 ' + challenge)
      return editable && answer === 'edit' ? 'edit' : answer === challenge
    },
  }
}

async function main() {
  check(process.stdin.isTTY && process.stdout.isTTY && process.argv.length === 2 &&
    !process.env.CLAUDECODE && !process.env.CLAUDE_PROJECT_DIR, '需要独立终端')
  const input = createInterface({ input: process.stdin, output: process.stdout, historySize: 0 })
  const done = new AbortController()
  input.on('close', () => done.abort())
  input.on('SIGINT', () => input.close())
  const ui = terminal(input, done.signal)
  let reviewer
  let close
  let expiry
  let monitorMode
  try {
    let config = read(configPath)
    if (!config) {
      const address = await ui.ask('尚未配对。请输入 TeamHub 根地址')
      check(address, '地址无效')
      const pairing = await connect(address)
      ui.show('首次连接 · 在本人网页「连接插件」输入此码', {
        site: pairing.site, code: pairing.pairing_code, warning: pairing.warning,
      })
      await ui.ask('完成后按回车')
      const result = await connect('')
      check(result.paired, '尚未完成连接')
      config = read(configPath)
    }
    if (config.url.startsWith('http:')) {
      check(await ui.confirm('HTTP 明文，仅限受信任的测试网络。继续连接', { site: config.url }))
    }
    display('普通与隔离模式使用同一份本机禁发词表。急停仅限当前配置、Hub 和账号。', {
      rules: process.env.TEAM_HUB_SHARED_TERMS_FILE === undefined ? '本机禁发词' : '本机及本人指定的共享禁发词',
    })
    if (!(await liveMode(config)).isolated) {
      display('请先在网页「小镇设置 → 安全与隐私」开启隔离模式，再启动审核终端。')
      return
    }
    reviewer = await authorize(config, ui)
    // Revoke pending local UI / provider work too, including when a member
    // changes modes twice while the reviewer waits for a human response.
    monitorMode = setInterval(async () => {
      try {
        const current = await liveMode(config, 1600)
        if (current.isolated && current.epoch === config.mode.epoch) return
      } catch (error) {
        if (error.status !== 401 && error.status !== 403) return
      }
      display('授权或协作模式已变化，本次审核已停止。')
      input.close()
    }, 2500)
    close = await listen(config, reviewer.expires, async (job, ready) => {
      const revoked = new AbortController()
      const signal = AbortSignal.any([done.signal, revoked.signal])
      const monitor = setInterval(() => {
        try {
          job.live()
          if (reviewer.expires <= now()) revoked.abort()
        } catch { revoked.abort() }
      }, 150)
      try {
        await handle(job, ready, reviewer, terminal(input, signal), signal)
      } catch {
        display('本次操作已停止。请核对授权、资料、敏感信息和信件进度，不要自动重试。')
      } finally {
        clearInterval(monitor)
        revoked.abort()
      }
    })
    display('独立审核终端已就绪 · 在原会话输入 /hub:inbox 或 /hub:delegate。按 Ctrl+C 退出。', {
      model: configured()?.model ?? '仅手写', expires: new Date(reviewer.expires * 1000).toISOString(),
    })
    expiry = setTimeout(() => input.close(), Math.max(1, reviewer.expires * 1000 - Date.now()))
    if (!done.signal.aborted)
      await new Promise((resolve) => done.signal.addEventListener('abort', resolve, { once: true }))
  } finally {
    clearTimeout(expiry)
    clearInterval(monitorMode)
    reviewer?.key.fill(0)
    close?.()
    input.close()
  }
}

main().catch(() => {
  process.stderr.write('审核终端无法启动。请单独打开本机终端，核对配对、服务版本和文件权限。\n')
  process.exitCode = 1
})
