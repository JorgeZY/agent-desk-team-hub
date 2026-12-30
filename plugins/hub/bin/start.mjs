// Register synchronously. The background hook may only attach to this state.
import fs from 'node:fs'
import { configPath, principal, read } from '../lib/local.mjs'
import { enter } from '../lib/runtime.mjs'
import { cleanTurns } from '../lib/turn.mjs'

try {
  const event = JSON.parse(fs.readFileSync(0, 'utf8'))
  if (event.hook_event_name === 'SessionStart' && !event.agent_id && !event.agent_type) {
    const config = read(configPath)
    if (config) {
      const ctx = principal(event, config)
      enter(ctx, config, { start: true })
    }
    cleanTurns(event)
  }
} catch {
  // Startup must not depend on Hub connectivity or Bridge availability.
}
