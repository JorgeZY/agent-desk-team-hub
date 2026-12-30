// Narrow tool guards, synchronous touch decisions and terminal cleanup only.
import fs from 'node:fs'
import { report } from '../lib/session.mjs'
import { decision } from '../lib/turn.mjs'
import { configPath, principal, read } from '../lib/local.mjs'
import { retire } from '../lib/runtime.mjs'
import { revoke } from '../lib/control.mjs'
import { client } from '../lib/link.mjs'

try {
  const raw = fs.readFileSync(0)
  if (raw.length <= 1024 * 1024) {
    const event = JSON.parse(raw.toString('utf8'))
    if (['SessionEnd', 'StopFailure'].includes(event.hook_event_name) && !event.agent_id && !event.agent_type) {
      try {
        const config = read(configPath)
        if (config) {
          const ctx = principal(event, config)
          const previous = retire(ctx, config, event)
          if (previous?.web) void revoke(previous, config, client(config, ctx))
        }
      } catch {
        // A locked temporary record must not prevent Bridge lifecycle delivery.
      }
    }
    // Parallel permission/question handlers must not relay a denied tool to the screen.
    const blocked = ['PreToolUse', 'PermissionRequest'].includes(event.hook_event_name) && decision(event)
    const result = blocked || await report(event)
    if (result) console.log(JSON.stringify(result))
  }
} catch {
  // No decision on malformed input. Never expose event content in a diagnostic.
}
