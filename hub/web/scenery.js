// One unit equals one art pixel. The sky, town and animated foreground have
// independent layers so idle map frames don't rebuild several thousand tiles.
import { rect as r, line as l, disc as d, spark, rng, gradient, cloud, mail } from './art.js'

export const width = 640,
  height = 360
const round = Math.round
const ink = '#422f48',
  shade = '#63405a',
  wood = '#a65b4d',
  plum = '#6a4256',
  peach = '#ffb47a',
  cream = '#fff0c3'
const dusk = {
  sky: ['#b789ad', '#f19987', '#ffca87', '#fff0ae'],
  far: '#d78880',
  near: '#a87080',
  hills: '#ec9c7c',
  sea: ['#684e70', '#a8667b', '#df8c77', '#8f6480'],
  cloud: '#ffdfa4',
  sun: '#fff7bd',
  grass: '#9ca263',
  stone: '#e7a979',
  lit: '#ffd580',
}
const seasons = {
  sunset: dusk,
  sun: {
    sky: ['#69b9d5', '#a5e2e3', '#ffedb8', '#ffe1ab'],
    far: '#9cc3b1',
    near: '#699597',
    hills: '#b8d6b3',
    sea: ['#347786', '#5fb4bb', '#99dfca', '#488e9f'],
    cloud: '#fff7d9',
    sun: '#fffedf',
    grass: '#93c66e',
    stone: '#f2c48b',
    lit: '#a5e1de',
  },
  moon: {
    sky: ['#202044', '#40437b', '#825688', '#f09586'],
    far: '#825984',
    near: '#514972',
    hills: '#af7591',
    sea: ['#1f254f', '#454477', '#78669b', '#373865'],
    cloud: '#cd98a8',
    sun: '#fff3c8',
    grass: '#53726e',
    stone: '#b97a73',
    lit: '#ffc15d',
  },
}
function plate(g, x, y, w, h, fill, trim = ink) {
  r(g, x + 2, y, w - 4, h, trim)
  r(g, x, y + 2, w, h - 4, trim)
  r(g, x + 2, y + 2, w - 4, h - 4, fill)
}
function horizon(g, m, rand) {
  gradient(g, width, height, [
    [0, m.sky[0]],
    [0.11, m.sky[1]],
    [0.24, m.sky[2]],
    [0.42, m.sky[3]],
    [1, m.sky[1]],
  ])
  const x = 405,
    y = 63
  d(g, x, y, 41, m.sun + '11')
  d(g, x, y, 33, m.sun + '25')
  d(g, x, y, 27, m.sun + '45')
  d(g, x, y, 24, m.sun)
  if (m === seasons.moon) {
    d(g, x + 8, y - 6, 21, '#5e4f82')
    for (let i = 0; i < 152; i++)
      r(g, width * rand(), 110 * rand(), 1, 1, rand() < 0.5 ? '#fff2c688' : '#eee4fc')
  } else
    for (let i = 0; i < 8; i++)
      r(g, x - 30 + rand() * 19, y + rand() * 25, 26 + rand() * 38, 1, m.sky[2] + 'aa')
  for (let i = 0; i < 62; i++)
    r(g, rand() * width, rand() * 113, 4 + rand() * 48, 1, rand() < 0.5 ? m.cloud + '55' : m.far + '38')
  for (let x = 0; x < width; x += 3) {
    let y = 92 - 15 * Math.sin(x / 36) - 10 * Math.cos(x / 22) - rand() * 3
    r(g, x, y, 3, 88, m.hills)
  }
  for (let k = 0; k < 2; k++) {
    const c = k ? m.near : m.far
    for (let x = -5; x < width;) {
      const w = 6 + round(rand() * 15),
        y = 84 + k * 29 + rand() * 40
      r(g, x, y, w, 185 - y, c)
      r(g, x, y, 2, 185 - y, m.cloud + '4a')
      if (rand() < 0.56) {
        r(g, x + 3, y - 3, 4, 3, c)
        r(g, x + 4, y - 9, 1, 8, c)
      }
      for (let j = 0; j < 6; j++)
        if (rand() > 0.3) r(g, x + 4 + round(rand() * (w - 7)), y + 3 + 5 * j, 2, 2, m.lit + 'b0')
      x += w - 1
    }
  }
  // A railway viaduct is visible through the gaps between houses.
  r(g, 0, 130, width, 8, shade)
  r(g, 0, 128, width, 2, peach)
  for (let x = 0; x < width; x += 19) r(g, x, 137, 5, 32, shade)
  r(g, 0, 153, width, 31, m.grass)
}
function tuft(g, x, y, size, colors, rand) {
  const [a, b, c, h] = colors
  for (let i = 0; i < 11; i++) {
    const px = x + Math.cos(i * 3.7) * size * 0.64,
      py = y + Math.sin(i * 3.7) * size * 0.51
    const radius = round(size * (0.38 + rand() * 0.18))
    d(g, px, py, radius + 1, a)
    d(g, px, py - 1, radius, b)
  }
  for (let i = 0; i < 25; i++) {
    let px = x + (rand() - 0.5) * size * 1.7,
      py = y + (rand() - 0.78) * size * 1.48
    d(g, px, py, round(size * (0.15 + rand() * 0.25)), i % 4 ? c : b)
    if (i % 2) r(g, px - 2, py - 2, 3, 2, h)
  }
}
const greens = ['#39434c', '#415f58', '#668750', '#abbd5c']
const golds = ['#714055', '#ae5941', '#e78640', '#ffcb62']
const coral = ['#713b52', '#b14b55', '#df6551', '#ffab64']
function tree(g, x, b, s, rand, palette = greens) {
  r(g, x - s * 0.52, b - 2, s, 3, '#723b533f')
  r(g, x - 4, b - s * 1.8, 8, s * 1.8, ink)
  r(g, x - 2, b - s * 1.8, 4, s * 1.8, wood)
  r(g, x - 3, b - s, 1, s, peach)
  l(g, x - 1, b - 16, x - s * 0.55, b - 31, shade, 3)
  l(g, x + 1, b - 25, x + s * 0.6, b - 42, shade, 3)
  tuft(g, x, b - s * 2.05, s, palette, rand)
  tuft(g, x - s * 0.46, b - s * 1.7, s * 0.65, palette, rand)
  tuft(g, x + s * 0.55, b - s * 1.75, s * 0.56, palette, rand)
}
function flowers(g, x, y, w, rand) {
  plate(g, x, y, w, 8, wood)
  r(g, x + 2, y + 2, w - 4, 2, peach)
  for (let j = 0; j < w - 3; j += 3) {
    const px = x + j + 2,
      py = y - 1 - rand() * 6
    r(g, px, py, 2, y - py + 1, j % 2 ? '#3b735f' : '#688343')
    if (rand() > 0.29) {
      r(g, px - 1, py, 4, 3, j % 3 ? '#fd745a' : rand() < 0.55 ? '#f97077' : '#ffcb55')
      r(g, px, py, 2, 1, cream)
    }
  }
}
function lamp(g, x, y) {
  r(g, x - 6, y - 2, 13, 3, plum)
  r(g, x - 3, y - 6, 7, 5, ink)
  r(g, x - 1, y - 35, 3, 30, ink)
  r(g, x, y - 32, 1, 24, '#e8985e')
  plate(g, x - 5, y - 45, 11, 14, '#ffca60')
  r(g, x - 2, y - 42, 5, 7, cream)
  r(g, x - 6, y - 45, 13, 2, ink)
  r(g, x - 4, y - 47, 9, 2, ink)
  r(g, x - 1, y - 50, 3, 4, ink)
  d(g, x, y - 38, 10, '#ffde7e22')
}
function bench(g, x, y) {
  r(g, x - 3, y - 1, 47, 2, '#8a425256')
  for (const i of [1, 35]) r(g, x + i, y - 16, 3, 16, ink)
  for (const k of [0, 6, 11]) {
    r(g, x - 1, y - 17 + k, 42, 5, ink)
    r(g, x, y - 17 + k, 40, 3, '#a85242')
    r(g, x, y - 17 + k, 40, 1, peach)
  }
}
function stonework(g, m, rand) {
  r(g, 0, 178, width, 142, m.stone)
  for (let j = 0; j < 15; j++) {
    const y = 178 + j * 9
    r(g, 0, y, width, 1, '#b3635f47')
    for (let i = -(j % 2) * 12; i < width; i += 24) {
      r(g, i, y, 1, 9, '#b3635f51')
      r(g, i + 1, y + 1, 23, 1, '#ffebac68')
      if (rand() < 0.4) r(g, i + 1, y + 1, 23, 7, rand() > 0.54 ? '#fbcc915a' : '#ab605035')
      if (rand() < 0.5) r(g, i + 4 + rand() * 12, y + 4, rand() * 6, 1, '#c579607a')
    }
  }
  for (let i = 0; i < 2; i++) {
    let x = i ? 546 : 0
    plate(g, x - 2, 229, 98, 19, '#738155', '#b77562')
    for (let j = 0; j < 25; j++) r(g, x + rand() * 93, 232 + rand() * 13, 2, 2, '#c3bc67')
    bench(g, x + (i ? 27 : 24), 242)
  }
  // Quay, canal and the reflected highlights on the face of the wall.
  for (const [dy, h, c] of [
    [0, 3, '#ffdb9e'],
    [3, 3, wood],
    [6, 9, plum],
    [15, 5, ink],
  ])
    r(g, 0, 290 + dy, width, h, c)
  for (let x = 0; x < width; x += 17) {
    r(g, x, 296, 2, 9, ink)
    r(g, x + 2, 297, 8, 2, '#c07a60')
  }
  for (let y = 310; y < height; y++)
    r(g, 0, y, width, 1, m.sea[y < 316 ? 0 : y < 322 ? 1 : y > 349 ? 3 : 2])
  for (let i = 0; i < 236; i++)
    r(g, rand() * width, rand() * 46 + 313, rand() * 28 + 4, 1 + rand(), m.sea[round(rand() * 3)])
  for (let x = 0; x < width; x += 37) {
    if (x > 263 && x < 363) continue
    r(g, x, 280, 36, 2, shade)
    r(g, x, 279, 36, 1, cream)
    r(g, x, 286, 36, 1, shade)
    r(g, x - 2, 276, 5, 17, ink)
    r(g, x - 2, 277, 5, 2, wood)
    r(g, x - 3, 275, 7, 2, '#ffddb1')
  }
  // A small timber footbridge crosses into the foreground.
  for (let x = 270; x < 370; x += 91) r(g, x, 293, 10, 67, ink)
  for (let y = 283; y < height; y += 7) {
    let x = 281 - Math.floor((y - 283) / 9)
    r(g, x, y, 640 - 2 * x, 7, shade)
    r(g, x, y, 640 - 2 * x, 5, '#b36a53')
    r(g, x, y, 640 - 2 * x, 1, '#ffb575')
    r(g, x + rand() * 42, y + 3, rand() * 22 + 9, 1, wood)
  }
  for (const side of [-1, 1])
    for (let k = 0; k < 4; k++) {
      const x = 320 + side * (39 + 3 * k),
        y = 283 + k * 24
      r(g, x - 3, y - 12, 7, 20, ink)
      r(g, x - 3, y - 10, 5, 17, wood)
      r(g, x - 4, y - 14, 9, 4, shade)
      r(g, x - 3, y - 14, 7, 2, peach)
      l(g, x, y - 7, x + 3 * side, y + 17, shade, 3)
      l(g, x, y - 8, x + 3 * side, y + 16, peach)
    }
}

// Build small shop fronts out of masonry, tile runs, panes and layered awnings.
const roofs = [
  ['#673952', '#a94d47', '#dc6a49', '#ffac65'],
  ['#374353', '#326563', '#40917b', '#7cc497'],
  ['#463658', '#615073', '#83668d', '#bd8894'],
  ['#754235', '#be6b36', '#f09c38', '#ffcf64'],
]
function tiles(g, x, y, w, ht, p, hip = true) {
  for (let k = 0; k < ht; k += 4) {
    const pad = hip ? Math.ceil((ht - k) * 0.42) : 0
    const a = x + pad,
      span = w - pad * 2
    r(g, a - 2, y + k - 1, span + 4, 6, ink)
    r(g, a, y + k, span, 4, p[1])
    r(g, a, y + k, span, 2, p[2])
    for (let t = 2 + (k % 8); t < span - 1; t += 8) {
      r(g, a + t, y + k, 1, 4, p[0])
      r(g, a + t + 1, y + k, 2, 1, p[3])
    }
    r(g, a, y + k, 2, 4, p[3])
    r(g, a + span - 3, y + k, 3, 4, p[0])
  }
  r(g, x - 2, y + ht, w + 4, 4, ink)
  r(g, x, y + ht, w, 1, p[3])
  r(g, x + 4, y + ht + 4, w - 8, 3, '#84404f99')
}
function gable(g, x, y, w, ht, p, wall) {
  const c = x + w / 2
  for (let k = 0; k < ht; k += 2) {
    let half = round(((w / 2) * k) / ht)
    r(g, c - half - 5, y + k, half * 2 + 10, 3, ink)
    r(g, c - half - 3, y + k, half * 2 + 6, 2, p[2])
    r(g, c - half - 3, y + k, 2, 2, p[3])
    if (half > 4) r(g, c - half + 3, y + k, half * 2 - 6, 2, wall)
    if (half > 9 && k % 6 === 0) r(g, c - half + 6, y + k, half * 2 - 12, 1, '#af49533a')
  }
  l(g, c, y + 6, x + 2, y + ht + 2, shade, 2)
  l(g, c, y + 6, x + w - 2, y + ht + 2, shade, 2)
  r(g, c - 3, y - 1, 6, 3, ink)
  r(g, c - 2, y - 3, 4, 3, p[3])
}
function pane(g, x, y, w, h, m, p) {
  plate(g, x - 2, y - 2, w + 4, h + 5, ink, shade)
  r(g, x, y, w, h, p[1])
  r(g, x + 1, y + 1, w - 2, h - 2, m.lit)
  r(g, x + 2, y + 2, w - 4, 3, '#ffefa6')
  r(g, x + 1, y + h - 5, w - 2, 4, '#b45b54')
  r(g, x + 2, y + 3, 1, h - 5, cream)
  for (let dx = 7; dx < w - 1; dx += 8) r(g, x + dx, y, 2, h, shade)
  r(g, x, y + 6, w, 2, shade)
  r(g, x - 3, y + h, w + 6, 2, peach)
}
function awning(g, x, y, w, p) {
  r(g, x - 2, y - 2, w + 4, 15, ink)
  r(g, x, y + 13, w, 5, '#52233866')
  for (let i = 0; i < w; i += 8) {
    let bright = i % 16 === 0,
      col = bright ? p[2] : cream
    r(g, x + i, y, 8, 10, col)
    r(g, x + i, y + 2, 8, 2, bright ? p[3] : '#fffefa')
    r(g, x + i, y + 9, 8, 2, bright ? p[1] : peach)
    r(g, x + i + 1, y + 10, 6, 3, bright ? p[1] : peach)
    r(g, x + i + 1, y + 10, 6, 2, col)
  }
}
function chimney(g, x, y) {
  plate(g, x, y, 11, 26, wood)
  r(g, x + 2, y + 2, 2, 20, peach)
  for (let k = 4; k < 22; k += 5) r(g, x + 4, y + k, 5, 1, shade)
  plate(g, x - 2, y - 2, 15, 7, peach)
}
function storefront(g, c, w, h, kind, m, rand) {
  const x = c - w / 2,
    base = 181,
    y = base - h,
    p = roofs[[0, 1, 0, 2, 3][kind]]
  const wall = ['#ffcd8a', '#f6bb81', '#ffdc9c', '#e79571', '#ffda91'][kind]
  const ornate = kind === 2
  r(g, x - 9, base - 3, w + 19, 8, '#5b27434c')
  r(g, x - 2, y, w + 4, h, ink)
  r(g, x, y + 1, w, h - 3, wall)
  for (let k = 0; k < 34; k++) {
    const xx = x + rand() * (w - 9),
      yy = y + rand() * (h - 7)
    r(g, xx, yy, 5, 2, rand() < 0.4 ? '#a0575130' : '#ffebbd88')
  }
  for (const i of [0, w - 5]) {
    r(g, x + i, y, 5, h - 2, p[0])
    r(g, x + i, y, 2, h - 2, p[2])
    for (let j = 4; j < h; j += 12) r(g, x + i - 1, y + j, 7, 2, shade)
  }
  r(g, x + 1, base - 8, w - 2, 6, shade)
  r(g, x + 1, base - 8, w - 2, 2, wood)
  const dx = c + (kind === 1 ? -22 : kind === 4 ? 21 : 0)
  const dw = ornate ? 26 : 18
  plate(g, dx - dw / 2 - 2, base - 38, dw + 4, 37, shade)
  r(g, dx - dw / 2, base - 36, dw, 32, p[1])
  pane(g, dx - dw / 2 + 3, base - 32, dw - 6, 16, m, p)
  r(g, dx + dw / 2 - 4, base - 13, 2, 2, cream)
  if (ornate) r(g, dx - 1, base - 36, 2, 32, shade)
  r(g, dx - dw / 2 - 4, base - 3, dw + 8, 4, ink)
  r(g, dx - dw / 2 - 4, base - 3, dw + 8, 2, '#fad399')
  const lower =
    kind === 1
      ? [[x + 38, w - 49]]
      : kind === 4
        ? [[x + 11, w - 47]]
        : [
            [x + 10, w / 2 - dw / 2 - 16],
            [dx + dw / 2 + 6, w / 2 - dw / 2 - 16],
          ]
  for (const [u, wide] of lower) {
    pane(g, u, base - 34, wide, 20, m, p)
    if (kind === 3) {
      for (let j = 0; j < wide - 4; j += 4) r(g, u + j + 2, base - 20, 3, 6, [p[3], p[2], '#ba4754'][j % 3])
    }
    flowers(g, u - 2, base - 12, wide + 4, rand)
  }
  if (!ornate) awning(g, c - Math.floor(w / 16) * 8, base - 46, Math.floor(w / 16) * 16, p)
  else {
    tiles(g, x - 3, base - 49, w + 6, 8, p, false)
    for (const i of [x + 6, x + w - 9]) r(g, i, base - 40, 3, 37, '#b16752')
  }
  if (kind === 0 || kind === 4) {
    chimney(g, x + 15, y - 26)
    gable(g, x - 3, y - 31, w + 6, 35, p, wall)
    r(g, c - 2, y - 22, 4, 21, wood)
    r(g, x + 6, y + 1, w - 12, 3, wood)
    pane(g, c - 9, y - 9, 18, 16, m, p)
    for (const i of [x + 10, x + w - 23]) pane(g, i, y + 9, 13, 14, m, p)
    r(g, x + 4, y + 24, w - 8, 2, shade)
  } else {
    if (!ornate) chimney(g, x + w - 22, y - 29)
    tiles(g, x - 5, y - 19, w + 10, 20, p)
    for (const u of [x + 12, x + w - 30]) pane(g, u, y + 11, 18, 15, m, p)
    if (!ornate) pane(g, c - 8, y + 11, 16, 15, m, p)
    r(g, x + 5, y + 30, w - 10, 3, p[0])
    r(g, x + 6, y + 30, w - 12, 1, peach)
    if (kind === 3) for (const a of [x + 8, x + w - 30]) flowers(g, a, y + 27, 22, rand)
  }
  if (ornate) {
    const top = 78
    plate(g, c - 23, top, 46, 54, '#ffc881')
    for (const a of [-20, 17]) r(g, c + a, top + 2, 3, 50, wood)
    r(g, c - 24, top + 40, 48, 4, shade)
    r(g, c - 21, top + 41, 42, 1, peach)
    tiles(g, c - 27, top - 12, 54, 12, roofs[2])
    gable(g, c - 19, top - 32, 38, 22, roofs[2], '#9d6980')
    r(g, c - 1, top - 45, 2, 16, ink)
    r(g, c, top - 43, 15, 7, '#ed6049')
    r(g, c, top - 42, 14, 1, '#ffbc7d')
    for (const [radius, color] of [
      [16, ink],
      [14, wood],
      [13, '#f8bc76'],
      [12, cream],
    ])
      d(g, c, top + 20, radius, color)
    for (let i = 0; i < 12; i++)
      r(g, c + 10 * Math.cos((i * Math.PI) / 6), top + 20 + 10 * Math.sin((i * Math.PI) / 6), 1, 1, ink)
    plate(g, c - 21, base - 60, 42, 17, plum)
    r(g, c - 18, base - 58, 36, 1, peach)
    mail(g, c, base - 52, '#cd5036')
  } else {
    // Distinct shop emblems: cup, sprout, book, and a tailor's spool.
    const sy = kind === 0 || kind === 4 ? base - 48 : y - 10
    plate(g, c - 13, sy - 10, 26, 20, plum)
    r(g, c - 10, sy - 8, 20, 1, p[3])
    if (kind === 0) {
      r(g, c + 3, sy - 2, 5, 6, cream)
      r(g, c + 3, sy, 3, 2, plum)
      r(g, c - 6, sy - 3, 10, 7, cream)
      r(g, c - 4, sy - 2, 6, 1, wood)
      r(g, c - 7, sy + 5, 14, 1, peach)
    } else if (kind === 1) {
      r(g, c - 1, sy - 2, 2, 8, '#8fd18c')
      d(g, c - 4, sy - 2, 3, '#91c973')
      d(g, c + 3, sy - 3, 3, '#c2e483')
      r(g, c - 4, sy + 4, 8, 2, peach)
    } else if (kind === 3) {
      for (const i of [-8, 1]) {
        r(g, c + i, sy - 4, 7, 9, cream)
        r(g, c + i, sy + 3, 7, 2, peach)
      }
    } else {
      r(g, c - 6, sy - 3, 12, 8, '#fc747d')
      for (const i of [-5, 4]) r(g, c - 8, sy + i, 16, 2, cream)
      l(g, c - 4, sy + 3, c + 3, sy - 3, cream)
    }
  }
}
const shops = [
  [69, 92, 74],
  [188, 104, 81],
  [320, 114, 82],
  [450, 102, 76],
  [569, 92, 76],
]
const lamps = [108, 246, 391, 531]
function build(m, rand) {
  const buffer = document.createElement('canvas')
  buffer.width = width
  buffer.height = height
  const g = buffer.getContext('2d')
  stonework(g, m, rand)
  for (const [x, s] of [
    [11, 33],
    [130, 23],
    [246, 31],
    [391, 24],
    [517, 34],
    [638, 29],
  ])
    tree(g, x, 176, s, rand, s % 2 ? golds : greens)
  shops.forEach(([x, w, h], k) => storefront(g, x, w, h, k, m, rand))
  for (const x of [11, 128, 511, 630]) tree(g, x, 192, 20, rand, x % 2 ? greens : coral)
  for (const x of lamps) lamp(g, x, 188)
  for (const x of [241, 379]) {
    flowers(g, x - 13, 180, 26, rand)
    tuft(g, x + 4, 179, 6, greens, rand)
  }
  // Telephone poles, dark cables and individual festoon bulbs.
  for (const x of [7, 252, 391, 633]) {
    const top = x === 7 || x === 633 ? 66 : 87
    r(g, x - 1, top, 3, 183 - top, ink)
    r(g, x - 5, top + 3, 11, 2, shade)
  }
  for (const [a, b, h, k] of [
    [7, 252, 69, 90],
    [391, 633, 90, 69],
  ]) {
    for (let j = a; j <= b; j++) {
      const v = (j - a) / (b - a),
        y = h + (k - h) * v + 13 * Math.sin(v * Math.PI)
      r(g, j, y, 1, 1, ink)
      if ((j - a) % 16 === 8) {
        r(g, j, y + 1, 1, 3, ink)
        r(g, j - 1, y + 4, 3, 3, cream)
        d(g, j, y + 5, 4, '#ffdb771c')
      }
    }
  }
  // Garden edges framing the open central square.
  for (const x of [0, 637]) {
    tree(g, x, 274, 24, rand, greens)
    for (let i = 0; i < 3; i++) tuft(g, x + (x ? -1 : 1) * i * 11, 286, 13, greens, rand)
  }
  for (const x of [72, 228, 385, 538]) flowers(g, x, 282, 30, rand)
  for (const x of [36, 246, 395, 603]) {
    tuft(g, x, 303, 12, golds, rand)
    tuft(g, x - 7, 309, 8, greens, rand)
  }
  for (const x of [277, 363]) lamp(g, x, 302)
  if (m === seasons.moon) {
    g.globalCompositeOperation = 'source-atop'
    r(g, 0, 0, width, height, '#20215c80')
    g.globalCompositeOperation = 'source-over'
    for (const x of lamps.concat([277, 363])) {
      let y = x === 277 || x === 363 ? 264 : 150
      d(g, x, y, 25, '#ffbf4818')
      d(g, x, y, 13, '#ffbf4835')
      r(g, x - 3, y - 5, 7, 10, cream)
    }
    for (const [x, w] of shops)
      for (const i of [-1, 1]) {
        r(g, x + i * (w * 0.5 - 21) - 5, 149, 10, 4, '#ffd67fbb')
        d(g, x + i * (w * 0.5 - 21), 152, 13, '#ffa75121')
      }
  }
  return buffer
}

function duck(g, x, y, phase) {
  r(g, x - 6 + phase, y + 1, 16, 1, '#ffe7bc')
  r(g, x - 4, y - 4, 10, 5, cream)
  r(g, x - 5, y - 4, 5, 3, '#fffbe4')
  r(g, x + 3, y - 8, 5, 7, '#fff9dc')
  r(g, x + 6, y - 7, 1, 1, ink)
  r(g, x + 8, y - 5, 3, 2, '#ff9955')
  r(g, x - 1, y - 2, 4, 1, peach)
}
function dial(g) {
  const now = new Date(),
    hour = now.getHours() % 12,
    minute = now.getMinutes()
  for (const [angle, len] of [
    [((hour * 60 + minute) * Math.PI) / 360, 5],
    [(minute * Math.PI) / 30, 8],
  ])
    l(g, 320, 98, 320 + len * Math.sin(angle), 98 - len * Math.cos(angle), ink, 2)
  r(g, 320, 98, 2, 2, wood)
}
export function scene(canvas, variant) {
  const m = seasons[variant],
    rand = rng(533),
    g = canvas.getContext('2d', { alpha: false })
  const bg = document.createElement('canvas')
  bg.width = width
  bg.height = height
  horizon(bg.getContext('2d'), m, rand)
  const layer = build(m, rand)
  const motes = Array.from({ length: 75 }, () => [rand() * width, rand() * height, rand()])
  return (t) => {
    g.drawImage(bg, 0, 0)
    for (const [x, y, z] of motes.slice(0, 13)) {
      cloud(
        g,
        ((x + (t / 1300) * (0.6 + z)) % (width + 92)) - 46,
        16 + y / 5,
        round(22 + z * 51),
        m.cloud + 'b9',
        m.cloud + '82',
      )
    }
    for (let i = 0; i < 4; i++) {
      const x = round((t / 107 + 190 - i * 13 + width) % (width + 80)) - 15
      const y = round(42 + (i % 2) * 5 + 3 * Math.cos(t / 1500 + i))
      const flap = round(2.5 * Math.sin(t / 210 + i / 2))
      l(g, x - 4, y - flap, x, y, m.near)
      l(g, x, y, x + 4, y - flap, m.near)
    }
    for (const x of [43, 224, 485, 543])
      for (let k = 0; k < 5; k++) {
        const v = (t / 1150 + k + x) % 5
        d(
          g,
          x + v * 2 + Math.sin(v * 2) * 1.5,
          (x === 224 ? 74 : 81) - v * 6,
          round(1 + v * 0.8),
          v > 3 ? '#fff2d336' : '#fff2d37a',
        )
      }
    g.drawImage(layer, 0, 0)
    dial(g)
    for (const [x, y, z] of motes) {
      const offset = Math.sin(z * 58 + t / 670)
      if (x < 258 || x > 369)
        r(
          g,
          x + offset * 6,
          313 + y / 8,
          round(3 + z * 10),
          1,
          offset > 0 ? m.cloud + 'ad' : m.sea[0] + '74',
        )
      if (z < 0.4 && y < 288 && y > 73 && offset > 0.52)
        spark(g, x + offset, y - 2 * Math.sin(t / 1800 + x), m.sun + 'd2', z < 0.14 ? 1 : 0)
    }
    g.save()
    g.beginPath()
    g.rect(0, 310, 269, 50)
    g.rect(371, 310, 269, 50)
    g.clip()
    for (let i = 0; i < 3; i++)
      duck(
        g,
        round((t / 178 + 148 - i * 21) % 720) - 18,
        327 + round(Math.sin(t / 450 + i) + Math.sin(i * 1.1) * 7),
        round(2 * Math.cos(t / 500 + i)),
      )
    g.restore()
    if (variant === 'moon')
      for (let j = 0; j < 12; j++) {
        const [x, y] = motes[j]
        if (Math.cos(t / 850 + j) > 0.21) spark(g, x, y / 5 + 4, cream, j % 2)
      }
  }
}
