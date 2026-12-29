// Narrow tool guards, synchronous touch decisions and terminal cleanup only.
import fs from 'node:fs'
import { report } from '../lib/session.mjs'

try {
  const raw = fs.readFileSync(0)
  if (raw.length <= 1024 * 1024) {
    const result = await report(JSON.parse(raw.toString('utf8')))
    if (result) console.log(JSON.stringify(result))
  }
} catch {
  // No decision on malformed input. Never expose event content in a diagnostic.
}
