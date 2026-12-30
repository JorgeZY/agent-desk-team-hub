// Synchronous, local, and independent of Bridge telemetry or pairing.
import fs from 'node:fs'
import { decision } from '../lib/turn.mjs'

try {
  const event = JSON.parse(fs.readFileSync(0, 'utf8'))
  if (event.hook_event_name !== 'PreToolUse' || typeof event.session_id !== 'string' ||
      !event.session_id || typeof event.tool_name !== 'string' || !event.tool_name) throw new Error()
  const result = decision(event, true)
  if (result) console.log(JSON.stringify(result))
} catch {
  process.stderr.write('TeamHub 无法核对本轮权限，已中止操作。\n')
  process.exitCode = 2
}
