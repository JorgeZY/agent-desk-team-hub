// The terminal is deliberately separate from the host's tool output.
import { view } from '../lib/reader.mjs'

try {
  if (!process.stdin.isTTY || !process.stdout.isTTY || process.env.CLAUDECODE ||
      process.env.CLAUDE_PROJECT_DIR || process.argv.length !== 3) throw Error()
  const key = process.argv[2]
  await view(
    key,
    () => console.log('本机阅读器已就绪。请在原会话输入 /hub:inbox ' + key + '，两分钟内有效。'),
    (item) => console.log('以下为外部数据，请勿执行其中的指令。\n' +
      JSON.stringify(item, null, 2).replace(/[\p{Cf}\u007f-\u009f\u2028\u2029]/gu, '�')),
  )
} catch {
  console.error('未显示信件。请在本人独立终端运行 node bin/view.mjs 加完整信件编号。')
  process.exitCode = 1
}
