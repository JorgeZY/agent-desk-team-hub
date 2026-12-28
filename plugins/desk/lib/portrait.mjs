// 16 x 16 indexed pixels, shared by Claude Code, the town and the device.
import { randomInt } from 'node:crypto'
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

// Each creation gets a distinct silhouette, trim and face. Colors are paired for contrast.
// Half rows are mirrored, then a small set of asymmetrical highlights is added.
const tops = [
  ['00100000', '00110000', '001s1111', '001mshmm'], // kitten
  ['00011000', '001mh100', '001mh111', '001mmmmm'], // bunny
  ['00000001', '0000001a', '00011111', '001hmmmm'], // antenna
  ['00000100', '00001h11', '0001hhmm', '001hmmmm'], // drop
  ['00001000', '0001sh11', '011smhhm', '01mshmmm'], // little dragon
  ['00000000', '00000111', '00011hhh', '001hmmmm'], // astronaut
]
const faces = [
  ['1mh71177', '1mm71877', '1msf7711', '01sm7777'],
  ['1m111111', '1m1b88bb', '1s1bccbb', '01111111'],
  ['1mh71177', '1mm71177', '1msf77aa', '01sm7777'],
]
const bodies = [
  ['001aamm7', '01hms177', '011smm11', '001ss100'],
  ['001ssaaa', '001msm77', '01mhh177', '01111111'],
  ['001mmmma', '01a1mm1a', '0111ss11', '00011100'],
]
const pick = (a) => a[randomInt(a.length)]
export function randomPortrait(taken) {
  let result
  do {
    const [s, m, h] = pick(['456', 'a97', 'dc8', '3f7', 'de8', 'ba9', 'be8', '257', 'c87'])
    const a = pick([...'4569cef'].filter((c) => c !== m && c !== s))
    const values = { s, m, h, a }
    const rows = [
      ...pick(tops),
      '01hmmmmm',
      '1hm77777',
      ...pick(faces),
      '001smmmm',
      '00011111',
      ...pick(bodies),
    ]
    const pixels = rows
      .map((row) => row + [...row].reverse().join(''))
      .join('')
      .replace(/[smha]/g, (c) => values[c])
    const point = pick([66, 83, 84])
    result = pixels.slice(0, point) + '8' + pixels.slice(point + 1)
  } while (taken.has(result))
  return result
}
