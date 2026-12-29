import { avatarData, encodeAvatar, symbols } from './avatar.mjs'
import { face } from './art.js'
import { portraitPixels } from './portraits.js'
import { portraits, sprite } from './sprites.js'

export const jsonLimit = 16384
const raw = /^(?:[0-9a-f]{256}|[0-9a-f]{1024}|[0-9a-f]{4096})$/

export function parsePortrait(text) {
  if (new TextEncoder().encode(text).length > jsonLimit) throw Error('头像 JSON 最多 16 KB。')
  const src = text
    .trim()
    .replace(/^```(?:json)?\s*/i, '')
    .replace(/```$/, '')
    .trim()
  if (raw.test(src)) return encodeAvatar({ pixels: src })
  let data
  try {
    data = JSON.parse(src)
  } catch {
    throw Error('请粘贴 AI 返回的完整头像 JSON。')
  }
  const key = encodeAvatar(data)
  // A full-resolution preset round trip should retain its hand-drawn idle
  // frames. Never use metadata to override edited pixels.
  const preset = portraits.find((p) => p.key === data.preset)
  if (preset && key === indexed(portraitPixels(preset.avatar))) return preset.avatar
  return key
}

export function exportPortrait(id) {
  const preset = portraits.find((p) => sprite(p.avatar) === sprite(id))
  if (preset) return { ...avatarData(indexed(portraitPixels(id))), preset: preset.key }
  return avatarData(id)
}

// Lossless for pixel art with up to 63 opaque colors. For larger palettes,
// split the widest RGB range at the median, weighted by pixel frequency.
function colorTable(colors) {
  const counts = new Map()
  for (const c of colors) counts.set(c, (counts.get(c) ?? 0) + 1)
  if (counts.size <= 63) return new Map([...counts.keys()].map((c) => [c, c]))
  const split = (list) => {
    const ranges = [0, 1, 2].map((i) => {
      const values = list.map((p) => p.rgb[i])
      return Math.max(...values) - Math.min(...values)
    })
    const range = Math.max(...ranges)
    const weight = list.reduce((sum, p) => sum + p.count, 0)
    return { list, range, weight, channel: ranges.indexOf(range) }
  }
  const groups = [
    split(
      [...counts].map(([hex, count]) => ({
        hex,
        count,
        rgb: hex.match(/../g).map((v) => parseInt(v, 16)),
      })),
    ),
  ]
  while (groups.length < 63) {
    groups.sort((a, b) => b.range - a.range)
    const { list, weight, channel } = groups[0]
    list.sort((a, b) => a.rgb[channel] - b.rgb[channel])
    let i = 0,
      sum = 0
    while (i < list.length - 1 && sum < weight / 2) sum += list[i++].count
    groups.splice(0, 1, split(list.slice(0, i)), split(list.slice(i)))
  }
  const hex = (rgb) => rgb.map((n) => n.toString(16).padStart(2, '0')).join('')
  const table = new Map()
  for (const { list, weight } of groups) {
    const avg = hex(
      [0, 1, 2].map((i) => Math.round(list.reduce((v, c) => v + c.rgb[i] * c.count, 0) / weight)),
    )
    for (const c of list) table.set(c.hex, avg)
  }
  return table
}

function indexed(grid) {
  const table = colorTable(grid.filter(Boolean))
  const palette = [...new Set(table.values())]
  const pixels = grid.map((c) => (c ? symbols[1 + palette.indexOf(table.get(c))] : '0')).join('')
  return encodeAvatar({ pixels, palette })
}

async function pngPortrait(file) {
  if (file.size > 4 * 1024 * 1024) throw Error('PNG 文件最多 4 MB。')
  const header = new DataView(await file.slice(0, 24).arrayBuffer())
  if (
    header.byteLength !== 24 ||
    header.getUint32(0) !== 0x89504e47 ||
    header.getUint32(4) !== 0x0d0a1a0a ||
    header.getUint32(8) !== 13 ||
    header.getUint32(12) !== 0x49484452
  )
    throw Error('请导入有效的 PNG 图片。')
  const width = header.getUint32(16),
    height = header.getUint32(20)
  if (!width || !height || Math.max(width, height) > 2048)
    throw Error('PNG 宽高需要在 1 到 2048 像素之间。')
  const side = Math.max(width, height) <= 32 ? 32 : 64
  const canvas = document.createElement('canvas')
  canvas.width = canvas.height = side
  const g = canvas.getContext('2d')
  const scale = side / Math.max(width, height)
  const w = Math.max(1, Math.round(width * scale)),
    h = Math.max(1, Math.round(height * scale))
  const source = await createImageBitmap(file, { imageOrientation: 'none' }).catch(() => {
    throw Error('无法读取 PNG 图片。')
  })
  try {
    g.imageSmoothingEnabled = scale < 1 && !Number.isInteger(1 / scale)
    g.imageSmoothingQuality = 'high'
    g.drawImage(source, Math.floor((side - w) / 2), side - h, w, h)
  } finally {
    source.close()
  }
  const { data } = g.getImageData(0, 0, side, side)
  const grid = []
  for (let i = 0; i < data.length; i += 4) {
    const rgb = (data[i] << 16) | (data[i + 1] << 8) | data[i + 2]
    grid.push(data[i + 3] < 128 ? null : rgb.toString(16).padStart(6, '0'))
  }
  if (!grid.some(Boolean)) throw Error('图片没有可见的像素。')
  return indexed(grid)
}

export async function readPortrait(file) {
  if (file.type === 'image/png' || /\.png$/i.test(file.name)) return pngPortrait(file)
  if (file.size > jsonLimit) throw Error('请导入不超过 16 KB 的头像 JSON。')
  return parsePortrait(await file.text())
}

export async function downloadPortrait(id, png) {
  let blob
  if (png) {
    const canvas = document.createElement('canvas')
    face(canvas, id, 800)
    blob = await new Promise((resolve) => canvas.toBlob(resolve, 'image/png'))
    if (!blob) throw Error('浏览器无法导出 PNG 图片。')
  } else {
    blob = new Blob([JSON.stringify(exportPortrait(id), null, 2)], { type: 'application/json' })
  }
  const a = document.createElement('a')
  a.href = URL.createObjectURL(blob)
  a.download = 'agent-desk-avatar.' + (png ? 'png' : 'json')
  a.click()
  setTimeout(() => URL.revokeObjectURL(a.href), 2000)
}
