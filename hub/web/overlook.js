// A small overlook on the same lake as the town. Painted at 240 × 96, with
// a quiet centre so a custom portrait never has to compete with the landscape.
import { rect, disc, rng, gradient, cloud, spark } from './art.js'

export function overlook(canvas) {
  const g = canvas.getContext('2d')
  const base = document.createElement('canvas')
  base.width = 240
  base.height = 96
  const b = base.getContext('2d'),
    rand = rng(391)
  const r = (...args) => rect(b, ...args)
  const d = (...args) => disc(b, ...args)
  const pick = (n) => Math.floor(rand() * n)
  gradient(b, 240, 96, [
    [0, '#849ed3'],
    [0.27, '#ffc69e'],
    [0.5, '#ffe6a6'],
    [1, '#b67583'],
  ])
  d(171, 27, 16, '#ffd6a0')
  d(171, 27, 13, '#fff2b9')
  d(171, 26, 12, '#fff6c8')
  for (const [x, y, w] of [
    [21, 19, 41],
    [71, 30, 22],
    [156, 34, 26],
    [188, 15, 28],
    [7, 35, 30],
  ]) {
    cloud(b, x, y, w, '#fff1cf', '#ffddbf')
  }
  for (let i = 0; i < 20; i++) r(pick(240), pick(36), pick(15) + 2, 1, '#fff2cc66')
  // Distant mountain folds and the village along the far bank.
  for (let x = 0; x < 240; x += 2) {
    const ridge = Math.round(37 + Math.sin(x / 9) * 4 + Math.sin(x / 17) * 3 + Math.sin(x / 5))
    r(x, ridge, 2, 54 - ridge, '#c99cad')
    const peak = Math.round(44 + Math.sin(x / 14) * 5 + Math.sin(x / 8) * 3)
    r(x, peak, 2, 55 - peak, '#9a839e')
  }
  for (let i = 0; i < 24; i++) {
    const x = pick(240),
      y = 46 + pick(7),
      w = 5 + pick(8)
    r(x, y, w, 55 - y, '#966e86')
    for (let j = 0; j < 4; j++) r(x - 1 + j, y - j, w + 2 - j * 2, 1, '#835c78')
    if (rand() < 0.65) r(x + 1, y + 1, 2, 2, '#ffcf82')
  }
  gradientSection()
  function gradientSection() {
    r(0, 54, 240, 14, '#9aa7bf')
    r(0, 54, 240, 2, '#c8b2bd')
    for (let i = 0; i < 82; i++) r(pick(240), 54 + pick(12), pick(11) + 1, 1, i % 3 ? '#e1b3b0' : '#b3bdd3')
    for (let i = 0; i < 16; i++) r(147 + pick(33), 54 + pick(10), pick(12) + 3, 1, '#ffe3a4')
  }
  // A grassy verge, fence, and planks underfoot.
  r(0, 65, 240, 31, '#485a59')
  r(0, 66, 240, 9, '#79a265')
  for (let i = 0; i < 180; i++) {
    const x = pick(240),
      y = 64 + pick(11)
    r(x, y, 2 + pick(3), 1, i % 2 ? '#b9bf6d' : '#386057')
  }
  for (const y of [56, 62]) {
    r(0, y, 240, 4, '#6a3c4b')
    r(0, y, 240, 1, '#ffbd75')
    r(0, y + 1, 240, 2, '#b16a52')
  }
  for (let x = 0; x < 250; x += 32) {
    r(x, 51, 5, 20, '#573344')
    r(x + 1, 52, 3, 16, '#b66d50')
    r(x, 51, 5, 1, '#ffce7d')
    r(x + 1, 52, 1, 15, '#e2995c')
    r(x + 2, 58, 1, 1, '#713948')
  }
  r(0, 70, 240, 26, '#673d49')
  for (let i = 0; i < 4; i++) {
    const y = 71 + i * 7
    r(0, y, 240, 6, i % 2 ? '#a36152' : '#b67358')
    r(0, y, 240, 1, '#dda16c')
    for (let j = 0; j < 20; j++) r(pick(240), y + 2 + pick(4), pick(12) + 1, 1, '#8b5050')
    for (let x = 12 + (i % 2) * 30; x < 240; x += 60) {
      r(x, y, 1, 6, '#603747')
      r(x + 2, y + 2, 1, 1, '#ffba78')
    }
  }
  r(96, 71, 48, 4, '#6a3a4a')
  r(101, 70, 38, 6, '#6a3a4a')
  function cherry(mirror) {
    b.save()
    if (mirror) {
      b.translate(240, 0)
      b.scale(-1, 1)
    }
    for (let i = 0; i < 62; i++) {
      const x = 10 + Math.round(Math.sin(i / 10) * 3) - Math.max(0, i - 45)
      r(x, 72 - i, 13, 1, '#543449')
      r(x + 2, 72 - i, 5, 1, '#895060')
      r(x + 11, 72 - i, 1, 1, '#bd6867')
      if (i > 26 && i < 50) r(x + Math.floor((i - 26) * 1.6), 72 - i, 12, 2, '#62394f')
    }
    for (let i = 0; i < 26; i++) {
      const x = pick(59),
        y = pick(23) - x / 6,
        size = 7 + pick(8)
      d(x, y + 4, size, '#9a4968')
      d(x, y + 1, size, '#cb5c74')
      d(x + 1, y - 2, size - 2, '#f6847f')
      d(x + 3, y - 4, size - 5, '#ffb08a')
    }
    for (let i = 0; i < 65; i++) {
      const x = pick(64),
        y = pick(31) - x / 5
      r(x, y, 2, 1, i % 2 ? '#ffd395' : '#ffaca1')
    }
    // Hanging glass lantern with copper cap and a golden wick.
    r(44, 13, 1, 17, '#693f52')
    r(41, 28, 7, 2, '#573248')
    r(39, 30, 11, 9, '#6e3746')
    r(40, 30, 9, 9, '#dd5941')
    r(42, 31, 5, 7, '#ffb454')
    r(43, 32, 3, 5, '#ffef9c')
    r(41, 39, 7, 2, '#573248')
    r(44, 41, 1, 4, '#d45335')
    for (let i = 0; i < 29; i++) {
      const x = pick(65),
        y = 79 + pick(20) + x / 6,
        size = 4 + pick(9)
      d(x, y + 2, size, '#273c48')
      d(x, y - 2, size - 2, '#27605d')
      d(x + 1, y - 4, size - 3, '#508970')
    }
    for (let i = 0; i < 30; i++) {
      const x = pick(66),
        y = 74 + pick(21) + x / 9
      r(x, y, 3, 1, i % 2 ? '#ffa973' : '#ffc17f')
      r(x + 1, y - 1, 1, 3, i % 2 ? '#ffd185' : '#ffedf0')
    }
    b.restore()
  }
  cherry(false)
  cherry(true)
  return (now) => {
    g.drawImage(base, 0, 0)
    for (let i = 0; i < 14; i++) {
      const y = (now / 140 + ((i * 23) % 83)) % 94
      const x = (i % 2 ? 176 : 0) + ((i * 19) % 72) + Math.cos(now / 1400 + i * 7) * 7
      rect(g, x, y, 2, 1, '#ffc7b6')
      rect(g, x + 1, y - 1, 1, 1, '#fff1dd')
    }
    for (let i = 0; i < 6; i++) {
      const phase = now / 650 + i * 21
      if (Math.sin(phase) > 0.2)
        spark(g, 63 + i * 23, 25 + ((i * 13) % 35), '#fff5be', Math.sin(phase) > 0.8 ? 1 : 0)
    }
  }
}
