import { fields } from './avatar.mjs'

// Native 64 px town characters. All coordinates are logical pixels. Clothing,
// hair, faces and props are separate so a pose never stretches the drawing.
const ink = '302033',
  white = 'fffbea',
  gold = 'ffdf73',
  light = 'fff4af'
const ramps = {
  brown: '482536 703440 a7533e d67c4d ffa95e ffdf89',
  black: '241c31 34273f 493957 625378 8d80a3 c5b2cb',
  ginger: '6e2935 ac3731 df5930 f78439 ffb849 ffe396',
  gold: '77373e b36036 e18b3a ffbe50 ffdf7a fff5b4',
  silver: '493959 817996 b1adc7 d6daed f1f1fb fffbf3',
  mint: '224455 296669 40958c 76c7af a9ebba edffc6',
  blue: '32284d 3a4582 5069b1 6992da 8dc5fc d2efff',
  violet: '3a2555 583780 8253b1 a979d4 cd9fee f9cef4',
  pink: '6c354f a34665 d56082 f389a0 ffb0bf ffe2ca',
  red: '69263d 982b3b cb3b39 e65842 ff8953 ffc582',
  teal: '20324a 24505b 227476 33a19a 63d5b7 b8f1c1',
  cream: '683c42 ae7051 deaa72 ffd591 ffe7b2 fff9d9',
  rose: '74213c 9c2d52 d24362 f46a77 ff9a92 ffcead',
  leaf: '2a3844 325750 39866b 56aa6c 9cdc83 f1f9ae',
  amber: '73353c b55335 e67a30 ffaa39 ffd351 fff395',
  navy: '231f38 323455 3e4771 505e8c 768fc2 b2cfea',
  plum: '361e40 582544 853e69 a95481 dd7fab ffbace',
  sky: '2c3b60 356192 4699bd 63bede 95e3ef d0fafa',
  peach: 'a94343 d06b51 ef9b69 ffd4a1 ffe3b8 fff2c9',
  warm: '993936 c6573e e18850 ffb97d ffd194 ffe8b4',
  tan: '7a3239 9e4639 c56540 e89159 fcb975 ffda95',
  umber: '56233a 773038 954037 bd6446 dc8158 f5a774',
  deep: '371f33 542338 71323b 91463e b7644c d67a53',
}
for (const key in ramps) ramps[key] = ramps[key].split(' ')
const { cream, amber, leaf, navy, rose, sky, brown } = ramps

// Span shading uses only the palette ramp. The lower right has a band of
// reflected color, the upper left a hand-stepped rim.
function sheet() {
  const pixels = Array(4096).fill(null)
  const box = (x, y, w, h, c) => {
    for (let j = Math.max(0, y); j < Math.min(64, y + h); j++)
      pixels.fill(c, 64 * j + Math.max(0, x), 64 * j + Math.min(64, x + w))
  }
  const dot = (x, y, c) => box(x, y, 1, 1, c)
  const bar = (x, y, w, c) => box(x, y, w, 1, c)
  function line(c, size, ...points) {
    for (let i = 2; i < points.length; i += 2) {
      const [x, y, a, b] = points.slice(i - 2, i + 2)
      const steps = Math.max(1, Math.abs(a - x), Math.abs(b - y))
      for (let k = 0; k <= steps; k++)
        box(Math.round(x + ((a - x) * k) / steps), Math.round(y + ((b - y) * k) / steps), size, size, c)
    }
  }
  function shade(rows, top, ramp, edge, tone) {
    rows.forEach(([l, r], i) => {
      const y = top + i
      const [a, b] = rows[i - 1] ?? [65, -1],
        [c, d] = rows[i + 1] ?? [65, -1]
      for (let x = l; x <= r; x++) {
        if (edge && (x === l || x === r || x < a || x > b || x < c || x > d)) dot(x, y, edge)
        else if (typeof ramp === 'string') dot(x, y, ramp)
        else {
          const h = rows.length,
            w = r - l
          let t = tone
          if ((i < h / 4 && x < r - w / 3) || (x === l + 2 && i < h * 0.6)) t++
          if (x > r - Math.max(2, w / 6) || i > h * 0.72) t--
          if (x === r - 1 || i >= h - 2 || (x === l + 1 && i > h / 2)) t--
          if (x > r - w / 7 && i > h * 0.72) t--
          dot(x, y, ramp[Math.min(5, Math.max(0, t))])
        }
      }
    })
  }
  function oval(x, y, w, h, ramp, edge = ink, tone = 3) {
    const rows = Array.from({ length: h }, (_, i) => {
      const inset = Math.round(((1 - Math.sqrt(1 - ((2 * i + 1) / h - 1) ** 2)) * w) / 2)
      return [x + inset, x + w - inset - 1]
    })
    shade(rows, y, ramp, edge, tone)
  }
  function stamp(x, y, tones, rows) {
    const colors = [ink, ...tones, white, gold, light]
    rows.forEach((r, j) =>
      [...r].forEach((v, i) => {
        if (v !== '.') dot(x + i, y + j, colors[+v])
      }),
    )
  }
  function spark(x, y, col = gold) {
    bar(x - 2, y, 5, col)
    box(x, y - 2, 1, 5, col)
    dot(x, y, white)
  }
  return { pixels, box, dot, bar, oval, line, stamp, spark }
}

function wardrobe(p, d, cloth, scarf, hands, walk) {
  const { box, bar, dot, line, oval, stamp } = p
  const dress = d.outfit === 'dress',
    cape = d.outfit === 'cape',
    straps = d.outfit === 'overalls'
  if (cape) {
    oval(9, 37, 46, 23, cloth, ink, 1)
    line(cloth[3], 1, 13, 53, 17, 55, 24, 57, 39, 57, 46, 55, 50, 53)
  }
  for (let i = 0; i < 2; i++) {
    const x = 21 + i * 13,
      y = 53 - (i === walk ? 2 : 0)
    box(x, y, 9, 9, ink)
    box(x + 1, y + 1, 7, 6, dress ? cream[5] : navy[2])
    bar(x + 1, y + 4, 7, scarf[2])
    stamp(x + i * 2 - 2, y + 5, brown, [
      '..00000000.',
      '.0433222100',
      '05443433210',
      '03222222110',
      '.000000000.',
    ])
    const a = 12 + i * 30
    oval(a, 39, 10, 16, cloth)
    oval(a + 1, 48, 9, 8, hands)
    box(a + 1, 48, 8, 3, cloth[1])
    bar(a + 1, 48, 8, cloth[4])
    bar(a + 2, 51, 6, ink)
    bar(a + 3, 52, 3, hands[4])
  }
  oval(17, 36, 30, 22, cloth)
  box(18, 49, 28, 8, ink)
  box(19, 48, 26, 8, cloth[2])
  box(21, 47, 20, 8, cloth[3])
  if (straps) {
    for (const x of [23, 37]) {
      box(x, 43, 4, 11, navy[1])
      box(x + 1, 43, 2, 9, navy[3])
      box(x + 1, 48, 2, 2, gold)
    }
    box(21, 51, 22, 5, navy[2])
    box(28, 51, 8, 4, navy[4])
    bar(29, 52, 6, navy[2])
  } else if (dress) {
    for (let i = 0; i < 4; i++) box(17 + i, 54 - i, 30 - 2 * i, 5, ink)
    box(18, 53, 28, 5, cloth[2])
    box(20, 52, 24, 4, cloth[3])
    for (const x of [21, 26, 37, 42]) box(x, 54, 1, 3, cloth[1])
    bar(18, 57, 28, cream[4])
    for (let x = 20; x < 46; x += 4) bar(x, 56, 2, white)
    box(27, 47, 10, 7, cream[5])
    bar(26, 48, 12, cream[3])
  } else {
    box(30, 44, 3, 12, cloth[1])
    box(33, 46, 1, 9, cloth[4])
    for (const y of [47, 51]) {
      box(31, y, 2, 2, amber[1])
      bar(31, y, 2, gold)
      dot(31, y, white)
    }
    for (const x of [22, 36]) {
      box(x, 50, 6, 4, cloth[2])
      bar(x, 50, 6, cloth[4])
      dot(x + 3, 51, gold)
    }
    bar(19, 55, 26, cloth[1])
    bar(21, 54, 20, cloth[4])
  }
  // A long, knotted end overlaps the jacket.
  line(ink, 6, 23, 43, 20, 49, 17, 51)
  line(scarf[2], 4, 24, 44, 21, 50, 18, 51)
  line(scarf[4], 1, 24, 45, 21, 50, 18, 52)
  bar(18, 53, 4, scarf[5])
  oval(18, 36, 28, 10, scarf)
  bar(22, 42, 16, scarf[2])
  bar(25, 43, 9, scarf[4])
  oval(19, 40, 7, 6, scarf, scarf[0])
  bar(21, 41, 3, scarf[5])
  box(38, 42, 3, 2, amber[1])
  bar(38, 42, 2, gold)
  dot(38, 42, white)
}

function locks(p, d, h, s) {
  const { oval, line, bar, dot } = p
  if (d.hair === 'short' || d.hair === 'curls') return
  const waves = d.hair === 'waves'
  oval(8, 7, 48, 38, h, ink, 1)
  if (d.hair === 'bun') {
    oval(13, 0, 18, 14, h)
    line(h[4], 1, 15, 5, 19, 2, 22, 2)
    line(h[1], 1, 22, 7, 26, 5, 27, 3)
    bar(15, 9, 13, s[3])
  }
  for (const i of [0, 1]) {
    if (d.hair === 'braids') {
      for (let j = 0; j < 4; j++) {
        const x = 6 + 41 * i + (j % 2)
        oval(x, 31 + j * 5, 10, 8, h, ink, 2)
        line(h[4], 1, x + 2, 34 + j * 5, x + 5, 32 + j * 5)
      }
      oval(8 + 41 * i, 49, 7, 5, s)
      dot(10 + 41 * i, 51, white)
      oval(7 + 41 * i, 53, 8, 5, h)
    } else if (waves) {
      const x = i * 43 + 3
      oval(x + 1, 23, 13, 20, h, ink, 2)
      oval(x - 1, 34, 14, 14, h, ink, 2)
      oval(x + 3, 42, 10, 10, h, ink, 2)
      line(h[3], 2, x + 5, 26, x + 6, 33, x + 2, 38, x + 2, 40, x + 6, 45, x + 6, 47)
      bar(x + 2, 37, 3, h[4])
    }
  }
}

function fringe(p, d, h, face) {
  const { bar, box, dot, line, oval } = p
  const curly = d.hair === 'curls',
    waves = d.hair === 'waves',
    short = d.hair === 'short'
  // Heights at one-pixel intervals keep individual locks distinct over the eyes.
  const bounds = short
    ? [
        29, 26, 24, 21, 20, 19, 17, 17, 18, 19, 18, 17, 16, 15, 16, 17, 18, 17, 16, 16, 15, 14, 13, 15, 16,
        17, 17, 18, 19, 18, 17, 18, 19, 19, 21, 24, 25, 28,
      ]
    : waves || d.hair === 'bun'
      ? [
          31, 30, 26, 23, 21, 20, 19, 19, 18, 18, 18, 17, 16, 16, 15, 15, 15, 14, 13, 13, 12, 13, 15, 16,
          17, 18, 18, 19, 19, 20, 20, 19, 20, 21, 22, 26, 28, 31,
        ]
      : [
          32, 31, 28, 24, 21, 19, 19, 20, 20, 21, 21, 20, 19, 18, 17, 19, 20, 20, 20, 21, 21, 21, 20, 19,
          17, 18, 19, 19, 20, 20, 20, 19, 19, 21, 24, 27, 31, 32,
        ]
  for (let i = 0; i < 38; i++) {
    const x = i + 13,
      end = bounds[i]
    const shade = i > 29 || i < 4 ? 1 : i > 23 || [6, 13, 14, 24].includes(i) ? 2 : 3
    if (i > 2 && i < 35) box(x, 11, 1, end - 11, h[shade])
    else box(x, 15, 1, end - 15, h[shade])
    dot(x, end - 1, h[Math.max(0, shade - 1)])
    dot(x, end, h[0])
    if (i > 2 && i < 35) dot(x, end + 1, face[2])
  }
  if (curly) {
    for (const [x, y, size] of [
      [9, 10, 14],
      [16, 5, 13],
      [23, 3, 14],
      [32, 4, 12],
      [39, 6, 12],
      [45, 12, 11],
      [13, 12, 10],
      [20, 9, 12],
      [28, 9, 10],
      [35, 9, 12],
    ]) {
      oval(x, y, size, size - 1, h, h[0], 2)
      line(h[4], 1, x + 2, y + 4, x + 4, y + 2, x + 6, y + 2)
      dot(x + 2, y + 5, h[5])
    }
  } else {
    line(h[4], 2, 16, 14, 20, 11, 24, 10, 29, 10)
    line(h[5], 1, 18, 13, 21, 11, 23, 11)
    bar(25, 10, 3, h[5])
    line(h[2], 1, 26, 16, 30, 10, 35, 8)
    line(h[4], 1, 29, 14, 32, 11, 35, 10)
    line(h[3], 1, 38, 10, 43, 13, 45, 16)
    dot(15, 16, h[4])
    bar(17, 15, 2, h[4])
    if (short) {
      line(h[2], 2, 29, 7, 28, 3, 24, 4)
      line(h[0], 1, 24, 3, 28, 2, 30, 4)
    }
  }
}

function features(p, d, h, face, eye, animal, blink, joy) {
  const { oval, bar, dot, box, line } = p
  if (animal) {
    const pointy = d.hair === 'fox'
    for (const x of [13, 35]) {
      oval(x + 1, 26, 14, 10, cream[5], null)
      if (pointy) oval(x - 2, 28, 20, 8, cream[5], null)
    }
    oval(23, 29, 18, 10, cream[5], null)
    if (d.hair === 'cat') {
      for (let i = 0; i < 3; i++) box(27 + 4 * i, 10, 2, i === 1 ? 7 : 5, h[2])
      for (const x of [11, 49]) {
        bar(x, 21, 4, h[1])
        bar(x + 1, 24, 3, h[2])
      }
    }
    if (pointy) {
      line(cream[4], 2, 30, 16, 30, 22, 31, 25, 31, 29)
      line(cream[5], 1, 31, 18, 31, 23)
    }
    for (const i of [0, 1]) {
      const x = i === 0 ? 12 : 51,
        k = i === 0 ? -1 : 1
      if (d.hair === 'cat') {
        for (const y of [30, 33]) line(h[0], 1, x, y, x + k * 6, y + (y === 30 ? -1 : 2))
      } else if (pointy) {
        for (let j = 0; j < 10; j++) {
          const a = x + k * (9 - j + (j === 4 ? 4 : 0))
          bar(i ? 49 : a, 26 + j, i ? a - 48 : 15 - a, ink)
          if (j > 0 && j !== 4) bar(i ? 48 : a + 2, 26 + j, i ? a - 49 : 14 - a, cream[5])
        }
      }
      bar(i ? 38 : 19, 20, 6, cream[4])
    }
  } else {
    bar(18, 22, 5, h[1])
    bar(41, 22, 5, h[1])
    dot(23, 23, h[1])
    dot(40, 23, h[1])
    bar(31, 31, 2, face[2])
    dot(31, 30, face[4])
  }
  for (const i of [0, 1]) {
    const x = i === 0 ? 19 : 39
    if (blink || joy) {
      if (joy) line(ink, 2, x - 1, 29, x + 1, 27, x + 3, 27, x + 5, 29)
      else {
        bar(x, 29, 6, ink)
        bar(x + 1, 30, 4, h[1])
      }
    } else {
      oval(x - 1, 24, 8, 8, white, null)
      oval(x, 24, 6, 8, ink, null)
      box(x + 1, 28, 4, 3, eye[1])
      bar(x + 1, 30, 4, eye[3])
      bar(x + 2, 31, 2, eye[4])
      if (!animal) bar(x - i, 24, 7, ink)
      box(x + 1, 25, 2, 2, white)
      dot(x + 4, 29, white)
      dot(x + 2, 27, eye[5])
    }
    const c = i === 0 ? 15 : 43
    oval(
      c,
      32,
      6,
      3,
      animal ? 'ff9a88' : ['e77967', 'e77053', 'c75345', 'aa4244', '8f3640'][fields.skin.indexOf(d.skin)],
      null,
    )
    for (const a of [1, 3]) bar(c + a, 33, 1, 'ffb695')
    if (d.glasses !== 'none') {
      const a = x - 4
      const frame =
        d.glasses === 'round'
          ? [
              a + 1,
              23,
              a + 3,
              21,
              a + 10,
              21,
              a + 12,
              23,
              a + 13,
              25,
              a + 13,
              29,
              a + 12,
              31,
              a + 10,
              33,
              a + 3,
              33,
              a + 1,
              31,
              a,
              29,
              a,
              25,
              a + 1,
              23,
            ]
          : [a, 23, a + 1, 22, a + 12, 22, a + 13, 23, a + 13, 30, a + 11, 32, a + 2, 32, a, 30, a, 23]
      line(ink, 1, ...frame)
      bar(a + 3, frame[3], 8, h[1])
      bar(a + 4, frame[3], 3, amber[4])
      bar(a + 1, 24, 2, white)
      dot(a + 1, 25, white)
      box(i === 0 ? 12 : 49, 25, 3, 2, ink)
      bar(29, 26, 6, ink)
      bar(30, 25, 4, amber[2])
    }
  }
  if (joy) {
    box(29, 34, 6, 3, ink)
    bar(30, 34, 4, white)
    bar(30, 36, 4, rose[3])
    bar(31, 37, 2, ink)
  } else if (animal) {
    bar(30, 32, 4, ink)
    bar(31, 33, 2, ink)
    line(ink, 1, 27, 34, 29, 35, 31, 34, 32, 34, 34, 35, 36, 34)
  } else {
    bar(30, 35, 4, face[0])
    dot(29, 34, face[0])
    dot(34, 34, face[0])
    bar(31, 36, 2, face[2])
  }
}

function ears(p, kind, h) {
  const { oval, bar, dot, box } = p
  const bunny = kind === 'bunny'
  for (const i of [0, 1]) {
    if (bunny) {
      const x = i ? 38 : 13
      oval(x, 0, 13, 25, h)
      oval(x + 3, 3, 7, 17, rose, rose[0])
      box(x + 5, 5, 2, 10, rose[4])
    } else {
      // Left and right ears share a contour but have different highlights.
      const x = kind === 'fox' ? (i ? 57 : 6) : i ? 54 : 9,
        dir = i ? -1 : 1
      for (let j = 0; j < 20; j++) {
        const w = Math.min(17, 2 + Math.ceil(j * 1.24))
        const start = x - dir * Math.floor(j / 5)
        const y = j + (kind === 'fox' ? 0 : 2)
        bar(i ? start - w + 1 : start, y, w, ink)
        if (j > 0) bar(i ? start - w + 2 : start + 1, y, w - 2, j < 4 ? h[1] : h[3])
        if (j > 4 && j < 17) bar(i ? start - w + 4 : start + 3, y, w - 7, j < 9 ? rose[1] : rose[4])
        if (j > 2 && j < 16) dot(start + dir, y, h[4])
      }
    }
  }
}

function bloom(p, x, y, col) {
  for (const [a, b] of [
    [0, -3],
    [-3, -1],
    [3, -1],
    [-2, 2],
    [2, 2],
  ])
    p.oval(x + a - 2, y + b - 2, 5, 5, col, col[1])
  p.oval(x - 2, y - 2, 5, 5, amber, amber[1])
  p.dot(x - 1, y - 1, white)
}

function headpiece(p, d, cloth, s, h) {
  const { line, bar, box, dot, oval, spark, stamp } = p
  switch (d.hat) {
    case 'beret':
      line(ink, 3, 30, 4, 32, 1, 34, 1)
      bar(32, 2, 3, cloth[3])
      oval(7, 3, 47, 14, cloth, ink, 3)
      oval(10, 7, 32, 10, cloth[3], null)
      line(cloth[4], 2, 12, 10, 17, 7, 24, 5, 33, 5)
      bar(18, 7, 6, cloth[5])
      line(cloth[2], 1, 36, 5, 39, 7, 40, 10)
      line(ink, 2, 10, 16, 14, 17, 23, 17, 36, 14, 48, 13, 51, 14)
      line(cloth[1], 2, 10, 14, 14, 15, 22, 15, 36, 12, 47, 11)
      line(cloth[4], 1, 10, 13, 14, 14, 22, 14, 36, 11, 47, 10)
      stamp(39, 6, amber, [
        '....0000',
        '..004540',
        '.0445640',
        '0455430.',
        '034420..',
        '0320....',
        '.0......',
      ])
      spark(44, 8, light)
      break
    case 'cap':
      oval(11, 2, 42, 21, cloth)
      bar(28, 1, 8, ink)
      bar(29, 2, 6, cloth[3])
      line(cloth[2], 1, 30, 3, 25, 7, 24, 13)
      line(cloth[4], 2, 15, 11, 20, 6, 24, 5)
      box(11, 14, 40, 7, cloth[1])
      line(ink, 2, 12, 20, 30, 18, 52, 19)
      oval(5, 14, 42, 8, cloth)
      line(cloth[5], 1, 10, 17, 20, 15, 32, 15)
      oval(35, 5, 10, 10, amber, cloth[0])
      spark(40, 9, white)
      break
    case 'wizard':
      for (let j = 0; j < 15; j++) {
        const left = 38 - Math.floor(Math.sqrt(j) * 7.2)
        const right = 46 - j + Math.floor((j * j) / 10)
        bar(left, j, right - left + 1, ink)
        if (j) {
          bar(left + 2, j, right - left - 3, cloth[2])
          bar(left + 3, j, Math.floor((right - left) / 2), cloth[3])
        }
      }
      line(s[4], 3, 13, 11, 26, 10, 45, 11)
      oval(2, 13, 59, 8, cloth, ink, 2)
      line(cloth[4], 1, 7, 16, 26, 14, 42, 14, 56, 16)
      bar(20, 20, 24, cloth[0])
      spark(33, 5)
      spark(18, 12)
      dot(28, 8, white)
      stamp(40, 8, amber, ['..00..', '.0440.', '046640', '054430', '.0330.', '..00..'])
      break
    case 'phones':
      line(ink, 4, 7, 27, 7, 18, 11, 10, 18, 5, 25, 3, 36, 3, 43, 5, 49, 10, 53, 17, 53, 27)
      line(s[3], 2, 8, 27, 8, 18, 12, 11, 19, 6, 26, 4, 36, 4, 43, 6, 49, 11, 54, 18, 54, 27)
      for (const x of [5, 49]) {
        oval(x, 20, 10, 16, navy)
        oval(x + 1, 22, 8, 12, s)
        box(x + 4, 25, 2, 5, s[1])
        bar(x + 4, 26, 2, white)
      }
      line(ink, 1, 54, 33, 52, 36, 47, 38, 42, 38)
      oval(39, 37, 6, 3, navy)
      break
    case 'flower':
      oval(45, 12, 10, 6, leaf)
      bloom(p, 46, 12, s)
      bloom(p, 40, 17, cream)
      break
    case 'leaf':
      stamp(24, 0, leaf, [
        '............00000',
        '0000......0045440',
        '054400...0455430.',
        '0444440.0454430..',
        '.0344430454330...',
        '..00344334300....',
        '....0033300......',
        '......030........',
        '.......0.........',
      ])
      bar(28, 8, 4, h[4])
      break
    case 'stars':
      line(amber[3], 1, 39, 13, 48, 16, 53, 15)
      spark(42, 13)
      spark(48, 17)
      spark(51, 10, light)
      bar(51, 17, 1, gold)
      box(52, 17, 1, 5, gold)
      spark(52, 23)
      break
    case 'bow':
      oval(34, 3, 10, 12, s)
      oval(45, 2, 11, 12, s)
      line(s[1], 1, 38, 7, 43, 9, 50, 6)
      line(s[5], 1, 38, 6, 43, 8, 50, 5)
      oval(41, 6, 7, 7, s)
      dot(43, 8, white)
      break
    case 'goggles':
      line(ink, 5, 10, 14, 24, 11, 36, 11, 50, 14)
      line(brown[2], 2, 11, 15, 24, 12, 36, 12, 50, 15)
      for (const x of [14, 34]) {
        oval(x, 6, 16, 12, amber)
        oval(x + 2, 8, 12, 8, sky)
        line(white, 1, x + 4, 12, x + 7, 9)
        line(sky[5], 1, x + 7, 13, x + 10, 10)
      }
      break
  }
}

function accessory(p, item, cloth, hands) {
  const { stamp, line, bar, box, oval, dot, spark } = p
  if (item === 'none') return
  let grip = 42
  switch (item) {
    case 'camera':
      line(brown[0], 2, 27, 45, 32, 49, 43, 49, 45, 42)
      stamp(28, 44, navy, [
        '.....0000000......',
        '.00000444440.0000.',
        '075555555555555550',
        '044443333333336670',
        '011111111111111110',
        '022222222222222220',
        '022222222222222220',
        '033333333333333330',
        '022222222222222220',
        '011111111111111110',
        '.0000000000000000.',
      ])
      oval(32, 46, 10, 10, navy)
      oval(34, 48, 6, 6, sky)
      box(35, 49, 2, 2, white)
      dot(30, 49, rose[3])
      break
    case 'letter':
      box(27, 45, 18, 12, ink)
      box(28, 46, 16, 10, cream[5])
      line(cream[2], 1, 28, 55, 35, 49, 43, 55)
      line(brown[1], 1, 28, 47, 35, 52, 36, 52, 43, 47)
      oval(34, 49, 5, 5, rose)
      break
    case 'star':
      stamp(30, 42, amber, [
        '......00......',
        '.....0550.....',
        '.....0460.....',
        '....046650....',
        '00005566550000',
        '04555566555440',
        '.036655545530.',
        '..0355555430..',
        '...04444430...',
        '..0544444430..',
        '..0443003440..',
        '..0330..0330..',
        '..000....000..',
      ])
      spark(34, 47, light)
      spark(47, 43)
      spark(27, 51)
      break
    case 'book':
      grip = 40
      box(23, 46, 20, 11, ink)
      box(24, 47, 18, 9, rose[2])
      box(32, 47, 2, 9, rose[0])
      for (const x of [24, 34]) {
        bar(x, 46, 8, cream[3])
        bar(x + 1, 45, 6, cream[5])
        bar(x + 1, 49, 6, gold)
        bar(x + 1, 50, 4, rose[1])
        dot(x + 3, 53, gold)
      }
      oval(21, 50, 5, 5, hands)
      break
    case 'coffee':
      oval(39, 46, 8, 8, cream)
      oval(41, 48, 4, 4, cloth[1])
      stamp(29, 45, cream, [
        '000000000000',
        '052222222250',
        '054444444450',
        '054555555530',
        '054555555530',
        '054555555530',
        '.0444444430.',
        '.0444444430.',
        '..03333330..',
        '...000000...',
      ])
      line(white, 1, 33, 43, 33, 41, 35, 39, 35, 38)
      line(white, 1, 37, 44, 39, 42, 39, 40)
      box(33, 49, 3, 2, rose[2])
      dot(34, 51, rose[2])
      grip = 40
      break
    case 'flower':
      line(leaf[0], 2, 41, 55, 44, 43)
      oval(36, 46, 7, 5, leaf)
      oval(44, 45, 7, 5, leaf)
      bloom(p, 44, 41, rose)
      break
    case 'lantern':
      grip = 46
      oval(48, 43, 9, 10, amber)
      oval(50, 45, 5, 6, cloth[0])
      box(47, 49, 11, 12, ink)
      box(48, 50, 9, 10, amber[2])
      box(49, 51, 7, 8, gold)
      oval(50, 52, 5, 6, light, null)
      bar(47, 51, 11, brown[1])
      bar(47, 58, 11, brown[1])
      bar(49, 60, 7, amber[1])
      spark(59, 51)
      break
    case 'brush':
      line(ink, 4, 37, 54, 49, 42)
      line(brown[3], 2, 38, 55, 50, 43)
      line(amber[4], 2, 47, 44, 50, 47)
      stamp(50, 34, rose, [
        '......0',
        '.....40',
        '...0440',
        '..04630',
        '.045530',
        '0455430',
        '045530.',
        '03330..',
        '.000...',
      ])
      break
  }
  if (grip < 45) line(cloth[0], 4, grip, 52, 46, 52)
  oval(grip, 50, 6, 6, hands)
  bar(grip + 1, 51, 3, hands[4])
}

export function characterPixels(d, blink = false, walk = -1, joy = false) {
  const p = sheet()
  const h = ramps[d.color],
    cloth = ramps[d.coat],
    s = ramps[d.scarf],
    face = ramps[d.skin]
  const animal = ['cat', 'fox', 'bunny'].includes(d.hair)
  const hands = animal ? h : face
  if (!animal) locks(p, d, h, s)
  else if (d.hair === 'bunny') {
    p.oval(6, 42, 11, 12, cream)
  } else if (d.hair === 'fox') {
    p.oval(0, 32, 17, 24, h)
    p.oval(2, 33, 11, 10, cream[5], null)
  } else {
    p.line(ink, 7, 12, 47, 7, 45, 3, 40, 3, 36)
    p.line(h[3], 5, 13, 48, 8, 46, 4, 41, 4, 37)
    p.bar(4, 40, 5, h[1])
    p.bar(6, 44, 5, h[1])
    p.oval(3, 35, 7, 6, h)
  }
  wardrobe(p, d, cloth, s, hands, walk)
  if (animal) {
    ears(p, d.hair, h)
    if (d.hair === 'bunny') p.oval(10, 12, 44, 29, h)
    else p.oval(8, 6, 48, 35, h)
  } else {
    p.oval(9, 5, 46, 35, h, ink, 2)
    for (const x of [10, 46]) {
      p.oval(x, 25, 8, 10, face)
      p.oval(x + 2, 28, 4, 4, face[1], null)
      p.dot(x + 2, 34, gold)
    }
    p.oval(13, 11, 38, 30, face)
    fringe(p, d, h, face)
  }
  features(p, d, h, face, cloth, animal, blink, joy)
  headpiece(p, d, cloth, s, h)
  accessory(p, d.item, cloth, hands)
  return p.pixels
}
