// Preview what will appear on the physical Desk without flattening the Hub artwork.
import { randomInt } from 'node:crypto'
import { avatarData, encodeAvatar, pocket } from './avatar.mjs'
import { companions, styleOf } from './companions.mjs'
import { DeskError } from './local.mjs'

const colors = [...'0123456789abcdef']
const dots = [
  '⬛',
  '🟤',
  '🟫',
  '🟥',
  '🔴',
  '🟧',
  '🟨',
  '🟡',
  '⬜',
  '🟩',
  '🟢',
  '🔵',
  '🟦',
  '🟣',
  '🟪',
  '🩷',
]

export function portrait(input) {
  try {
    const key = encodeAvatar(input)
    const data = avatarData(key)
    const rows = pocket(key).match(/.{16}/g)
    const preview = rows.map((row) => [...row].map((p) => dots[colors.indexOf(p)]).join('')).join('\n')
    return { key, description: { ...data, size: data.design ? 64 : data.pixels.length, preview } }
  } catch (err) {
    throw new DeskError(err.message)
  }
}

// Prefer a new silhouette until this owner has one of every kind. All choices
// are persisted as actual pixels, so no random seed or model call is needed later.
export function randomPortrait(taken) {
  const styles = new Set([...taken].map((key) => styleOf(key)?.kind))
  const available = [...companions].filter(([key]) => !taken.has(key))
  const fresh = available.filter(([, style]) => !styles.has(style.kind))
  const pool = fresh.length ? fresh : available
  return pool[randomInt(pool.length)][0]
}
