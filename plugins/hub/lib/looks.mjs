// The Hub exposes this same public data at /assets/looks.mjs without Node imports.
import { readFileSync } from 'node:fs'

export default JSON.parse(readFileSync(new URL('./looks.json', import.meta.url), 'utf8'))
