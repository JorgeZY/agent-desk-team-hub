// Standalone local stop. It can run outside the project while Claude is busy.
// Only opaque route aliases are printed. Stop first, then attempt cleanup.
import { check, configPath, read } from '../lib/local.mjs'
import { routeName, routes, safety, scopeFolder, setStopped } from '../lib/runtime.mjs'

const [op, selector, ...extra] = process.argv.slice(2)
const stop = op === 'stop'
let applied = false
try {
  const config = read(configPath)
  check(config && typeof config.url === 'string' && new URL(config.url).origin === config.url &&
    /^[a-f0-9]{32}$/.test(config.member) && !extra.length, '无效连接或参数')
  const all = selector === '--all'
  const scope = '仅限本机当前配置、当前 Hub 和账号，其他配置请分别操作。'
  if (op === 'list' && !selector) {
    for (const ctx of routes(config)) {
      let status = '状态待核实'
      try { status = safety(ctx).stopped ? '已停止' : '未紧急停止' } catch {}
      console.log(routeName(ctx), status)
    }
  } else {
    check((stop || op === 'resume') && selector, '无效参数')
    if (all) {
      setStopped({ folder: scopeFolder(config) }, true, stop)
      applied = true
    }
    const list = routes(config).filter((ctx) => all || routeName(ctx) === selector)
    if (!all) {
      check(list.length === 1, '原路由不存在')
      setStopped(list[0], false, stop)
      applied = true
    }
    if (stop) {
      console.log('本机已停。' + scope + '请另行中断当前 Claude 回合，已发出的请求须核实。')
      const { shutdown } = await import('../lib/control.mjs')
      const { client } = await import('../lib/link.mjs')
      for (const ctx of list) {
        const ack = await shutdown(ctx, config, (...args) => client(config, ctx)(...args))
        if (ack !== true) console.log(routeName(ctx), '远端待核实')
      }
    } else {
      console.log('已解除所选范围的停止标记。' + scope + '旧授权不恢复。')
    }
  }
} catch {
  console.error(applied ? '本机标记已更新，清理结果待核实。' :
    '操作未确认，请检查本机配对和权限。用法为 list、stop 或 resume 加路由编号或 --all。')
  process.exitCode = 1
}
