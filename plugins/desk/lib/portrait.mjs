// 16 x 16 indexed pixels, shared by Claude Code, the town and the device.
import { randomInt } from 'node:crypto'
import { companions, styleOf } from './companions.mjs'
import { check } from './local.mjs'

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
  const rows = input.pixels
  check(
    Array.isArray(rows) &&
      rows.length === 16 &&
      rows.every((row) => typeof row === 'string' && /^[0-9a-f]{16}$/.test(row)),
    '请按 16 行提供 pixels，每行 16 个小写十六进制字符。',
  )
  const pixels = rows.join('')
  check(
    pixels.replaceAll('0', '').length >= 8 && new Set(pixels).size >= 2,
    '头像需要至少 8 个可见像素和 2 种像素值。',
  )
  return {
    pixels,
    // An offline preview readable in a fixed-width terminal. The actual palette is indexed.
    preview: rows.map((row) => [...row].map((p) => dots[colors.indexOf(p)]).join('')).join('\n'),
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
