// Shared by Claude Code and the Hub. The order of the v1 fields and options
// is part of the stored format. Append new choices, never reorder them.
import catalogue from './looks.mjs'

export const { fields, palette, symbols } = catalogue
export const lookFormat = 'agent-desk-look-v1'
const entries = Object.entries(fields)
const sides = [16, 32, 64]
function requireThat(ok, message) {
  if (!ok) throw Error(message)
}

export function lookKey(design) {
  requireThat(
    design &&
      typeof design === 'object' &&
      !Array.isArray(design) &&
      Object.keys(design).length > 0 &&
      Object.keys(design).every((k) => Object.hasOwn(fields, k)),
    '请按人物规范提供 design，只填写列出的造型选项。',
  )
  const parts = entries.map(([field, choices]) => {
    const index = Object.hasOwn(design, field) ? choices.indexOf(design[field]) : 0
    requireThat(index >= 0, field + ' 选项无效，请使用 ' + choices.join(' / ') + '。')
    return index.toString(16)
  })
  return 'look1-' + parts.join('')
}

export function designOf(id) {
  if (!id.startsWith('look1-')) return null
  const key = id.slice(6)
  requireThat(key.length === entries.length && /^[0-9a-f]+$/.test(key), '人物编码无效。')
  const design = {}
  for (const [i, [field, choices]] of entries.entries()) {
    const choice = choices[parseInt(key[i], 16)]
    requireThat(choice !== undefined, '人物选项超出范围。')
    design[field] = choice
  }
  return design
}

export function gridOf(id) {
  const [pixels, rgb] = id.split('~')
  return { pixels, side: Math.sqrt(pixels.length), colors: rgb ? rgb.match(/.{6}/g) : palette }
}

export function encodeAvatar(data) {
  requireThat(data && typeof data === 'object' && !Array.isArray(data), '请提供头像 JSON 对象。')
  if (Object.hasOwn(data, 'design')) {
    requireThat(
      !Object.hasOwn(data, 'pixels') &&
        !Object.hasOwn(data, 'palette') &&
        (data.format === undefined || data.format === lookFormat),
      '人物造型和像素图请选择一种格式。',
    )
    return lookKey(data.design)
  }
  const rows = data.pixels
  const side = typeof rows === 'string' ? Math.sqrt(rows.length) : rows?.length
  requireThat(sides.includes(side), '像素图需要 16 × 16、32 × 32 或 64 × 64。')
  requireThat(
    data.format === undefined || data.format === 'agent-desk-' + side + '-v1',
    'format 和像素尺寸不一致，请检查头像规范。',
  )
  requireThat(
    typeof rows === 'string' ||
      (Array.isArray(rows) && rows.every((r) => typeof r === 'string' && r.length === side)),
    '需要 ' + side + ' 行像素，每行恰好 ' + side + ' 个字符。',
  )
  const pixels = typeof rows === 'string' ? rows : rows.join('')
  const colors = data.palette
  if (colors !== undefined) {
    requireThat(
      side !== 16 &&
        Array.isArray(colors) &&
        colors.length > 0 &&
        colors.length < symbols.length &&
        colors.every((c) => typeof c === 'string' && /^[0-9a-f]{6}$/.test(c)),
      '自选调色板仅用于 32 或 64 像素图，提供 1 到 63 个小写六位 RGB 色值。',
    )
  }
  const allowed = symbols.slice(0, (colors ?? palette).length + 1)
  requireThat(
    [...pixels].every((v) => allowed.includes(v)),
    '像素包含无效字符或超出调色板范围。',
  )
  requireThat(
    pixels.replaceAll('0', '').length >= 8 && new Set(pixels).size >= 2,
    '头像需要至少 8 个可见像素和 2 种像素值。',
  )
  return colors ? pixels + '~' + colors.join('') : pixels
}

export function avatarData(id) {
  const design = designOf(id)
  if (design) return { format: lookFormat, design }
  const { pixels, side, colors } = gridOf(id)
  requireThat(sides.includes(side), '像素编码无效。')
  return {
    format: 'agent-desk-' + side + '-v1',
    ...(colors === palette ? {} : { palette: colors }),
    pixels: Array.from({ length: side }, (_, i) => pixels.slice(i * side, (i + 1) * side)),
  }
}

export function validAvatar(id) {
  if (typeof id !== 'string' || id.length > 64 * 64 + 1 + 6 * (symbols.length - 1)) return false
  if (/^(fox|raccoon|chick|snow|panda|mint)$/.test(id)) return true
  if (/^[0-9a-f]{256}$/.test(id)) return !/^0+$/.test(id)
  try {
    return encodeAvatar(avatarData(id)) === id
  } catch {
    return false
  }
}

// The Desk is a different illustration at 16 px, with features deliberately
// aligned to that grid. A dot leaves the existing layer untouched.
function tinyLook(design) {
  const { tones, layers, body } = catalogue
  const grid = [...body.join('')]
  const colors = {}
  for (const [field, pair] of [
    ['color', 'hH'],
    ['skin', 'Ss'],
    ['coat', 'cC'],
    ['scarf', 'RA'],
  ]) {
    const tone = tones[design[field]]
    colors[pair[0]] = tone[0]
    colors[pair[1]] = tone[1]
  }
  if (['cat', 'fox', 'bunny'].includes(design.hair)) colors.S = colors.h
  for (const [field, variants] of Object.entries(layers)) {
    const part = variants[design[field]]
    if (!part) continue
    const [x, y, rows] = part
    rows.forEach((row, j) =>
      [...row].forEach((v, i) => {
        if (v !== '.') grid[(y + j) * 16 + x + i] = v
      }),
    )
  }
  return grid.map((v) => colors[v] ?? v).join('')
}

const rgb = (hex) => hex.match(/../g).map((c) => parseInt(c, 16))
const deskColors = palette.map(rgb)
function nearest(hex) {
  const [r, g, b] = rgb(hex)
  const errors = deskColors.map(([x, y, z]) => 3 * (r - x) ** 2 + 4 * (g - y) ** 2 + 2 * (b - z) ** 2)
  return symbols[1 + errors.indexOf(Math.min(...errors))]
}

export function pocket(id) {
  const design = designOf(id)
  if (design) return tinyLook(design)
  if (id.length <= 256) return id
  const { pixels, side, colors } = gridOf(id)
  const lookup = ['0', ...colors.map(nearest)]
  const step = side / 16
  // Sparse stars and line art must not vanish completely on the Desk.
  const coverage = Math.min(
    (step * step) / 4,
    Math.max(1, Math.floor(pixels.replaceAll('0', '').length / 256)),
  )
  // Ignore transparency inside covered cells. Preserve narrow contours and
  // break equal votes by scan order, just as the Hub's Desk projection does.
  let result = ''
  for (let y = 0; y < side; y += step) {
    for (let x = 0; x < side; x += step) {
      const votes = new Map()
      let count = 0
      for (let j = y; j < y + step; j++) {
        for (let i = x; i < x + step; i++) {
          const tone = lookup[symbols.indexOf(pixels[j * side + i])]
          if (tone === '0') continue
          count++
          votes.set(tone, (votes.get(tone) ?? 0) + 1)
        }
      }
      let choice = '0',
        most = 0
      if (count >= coverage) {
        for (const [tone, n] of votes) {
          if (n > most) {
            choice = tone
            most = n
          }
        }
      }
      result += choice
    }
  }
  return result
}
