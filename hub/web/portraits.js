import { companions, styleOf } from './companions.js'
import { presets, residentsByPixel, sprite } from './sprites.js'
import { designOf, gridOf, symbols } from './avatar.mjs'
import { characterPixels } from './characters.js'
// Original town portraits on a 32px grid. Palette ramps run dark to light.
// Every edge is placed on whole pixels, including the one-pixel idle frames.
const ink = '382537',
  chestnut = '673743',
  white = 'fff9dd',
  lemon = 'ffe28b',
  blush = 'f18475'
const amber = ['8a383a', 'd25938', 'ff9045', 'ffc965', 'ffeb9f']
const aqua = ['204357', '206b70', '349489', '75d7ab', 'c5f2c5']
const sky = ['2c355c', '42589b', '6386cc', '8fc6ee', 'cef5fd']
const rose = ['81364e', 'bd4660', 'ee6975', 'ffa39a', 'ffd7ad']
const iris = ['46345f', '66519c', '9377cf', 'c39bec', 'fed2ef']
const pine = ['29434b', '376667', '55a08e', '9dd880', 'f1f8b0']
const cocoa = ['532835', '85473f', 'c5724d', 'efaa63', 'ffe39d']
const ice = ['675175', 'a597bd', 'd8cfe1', 'fff5e6', 'fffef4']
const honey = ['843e35', 'c86f35', 'f4a32c', 'ffda5e', 'ffefab']
const night = ['302237', '45324b', '644563', '896389', 'd1988b']
const brick = ['812937', 'c23939', 'ed5b3c', 'ff9354', 'ffcf8e']
const orchid = ['49305d', '7e4b9d', 'b776c6', 'f2a4d9', 'ffdfa3']
const coats = [amber, aqua, sky, rose, iris, pine, cocoa, ice, honey, night, brick, orchid]
const trimColors = [brick, sky, pine, iris, rose, honey, aqua]
const skin = ['af5450', 'd7765c', 'f1a372', 'ffd59a', 'ffe4b8']
const tan = ['743d41', 'a65445', 'cd7750', 'eb9969', 'ffbc80']

function canvas() {
  const pixels = Array(32 * 32).fill(null)
  const box = (x, y, w, h, c) => {
    for (let j = Math.max(0, y); j < Math.min(32, y + h); j++)
      for (let i = Math.max(0, x); i < Math.min(32, x + w); i++) pixels[j * 32 + i] = c
  }
  const dot = (x, y, c) => box(x, y, 1, 1, c)
  const bar = (x, y, w, c) => box(x, y, w, 1, c)
  function stamp(x, y, ramp, rows) {
    const map = [ink, ...ramp, white, lemon, blush, chestnut]
    rows.forEach((line, j) =>
      [...line].forEach((v, i) => {
        if (v !== '.') dot(x + i, y + j, map[+v])
      }),
    )
  }
  // Inset pairs for a hand-stepped silhouette, with an internal one-pixel outline.
  function solid(x, y, w, cuts, ramp, light = 3) {
    const ranges = cuts.map((d) => (Array.isArray(d) ? d : [d, d]))
    for (let j = 0; j < ranges.length; j++) {
      const [a, b] = ranges[j]
      const left = x + a,
        right = x + w - b - 1
      if (right < left) continue
      for (let i = left; i <= right; i++) {
        let tone = light
        const inside = (k) =>
          k >= 0 && k < ranges.length && i >= x + ranges[k][0] && i < x + w - ranges[k][1]
        if (j >= ranges.length - 3 || i >= right - 2) tone--
        if (j < 3 || i === left + 1) tone++
        if (i === right - 1 && j > ranges.length / 2) tone--
        const edge = i === left || i === right || !inside(j - 1) || !inside(j + 1)
        dot(i, y + j, edge ? ink : ramp[Math.max(0, Math.min(4, tone))])
      }
    }
  }
  function star(x, y, c = lemon) {
    bar(x - 1, y, 3, c)
    box(x, y - 1, 1, 3, c)
    dot(x, y, white)
  }
  function leaf(x, y) {
    stamp(x, y, pine, [
      '.......0000',
      '000..004540',
      '0540045430.',
      '.03303400..',
      '...0300....',
      '....0......',
    ])
  }
  return { pixels, box, bar, dot, stamp, solid, star, leaf }
}

function eyes(p, y, gap, blink, irisColor, skinTone, joy = false) {
  const { dot, box, bar } = p
  for (let left = 0; left < 2; left++) {
    const x = left ? 16 + gap : 14 - gap
    if (blink || joy) {
      bar(x - 1, y + 2, 4, ink)
      if (joy) {
        dot(x - 1, y + 3, ink)
        dot(x + 2, y + 3, ink)
      }
    } else {
      box(x, y, 2, 4, ink)
      bar(x - (left ? 0 : 1), y, 3, ink)
      dot(x, y + 1, white)
      dot(x + 1, y + 3, irisColor)
    }
    const cheek = left ? x + 1 : x - 2
    bar(cheek, y + 4, 3, skinTone)
    dot(cheek + 1, y + 4, 'ffb598')
  }
}

function satchel(p, x, y) {
  const { stamp } = p
  stamp(x, y, cocoa, ['.00000.', '0444330', '0327730', '0124210', '0333320', '.00000.'])
}

function clothes(p, cloth, scarf, style, walk, hands = skin) {
  const { bar, dot, box, solid, stamp } = p
  const long = style === 'robe' || style === 'skirt'
  // Boots, cuffs and a soft diagonal fall of light on the jacket.
  for (const j of [0, 1]) {
    const x = 10 + j * 7,
      y = 26 + (j === walk ? -1 : 0)
    box(x, y, 5, 5, ink)
    bar(x + 1, y + 1, 3, cloth[1])
    bar(x + 1, y + 2, 3, cloth[3])
    box(x + j - 1, y + 3, 6, 3, ink)
    bar(x + j, y + 3, 4, '713e43')
    dot(x + j, y + 3, 'd68c57')
    solid(6 + 14 * j, 19, 6, [2, 1, 1, 0, 0, 0, 0, 0, 1, 2], cloth)
    bar(7 + 14 * j, 25, 4, cloth[1])
    bar(7 + 14 * j, 26, 4, cloth[4])
    bar(8 + 14 * j, 27, 2, hands[3])
  }
  solid(8, 18, 16, [4, 2, 2, 2, 2, 1, 1, 1, long ? 0 : 1, long ? 0 : 1, long ? 0 : 2], cloth)
  for (const x of [11, 20]) box(x, 22, 1, 4, cloth[2])
  bar(11, 27, 10, cloth[1])
  bar(12, 26, 8, cloth[4])
  if (style === 'skirt') {
    box(13, 23, 6, 3, ice[3])
    bar(10, 26, 12, ice[2])
    bar(11, 27, 10, white)
    for (const x of [13, 17, 20]) dot(x, 26, cloth[3])
  } else if (style === 'robe') {
    bar(10, 25, 12, cloth[0])
    bar(11, 26, 10, scarf[2])
    box(15, 25, 2, 2, lemon)
    box(17, 22, 1, 3, cloth[0])
  } else {
    box(15, 22, 2, 5, cloth[1])
    dot(16, 23, lemon)
    dot(16, 25, lemon)
    bar(12, 24, 2, cloth[4])
    bar(18, 24, 2, cloth[4])
  }
  if (style === 'pack' || style === 'skirt') {
    for (let i = 0; i < 7; i++) {
      bar(19 - i, 20 + i, 2, '803d33')
      dot(19 - i, 20 + i, 'cd7950')
    }
    satchel(p, 8, 23)
  }
  // Knotted scarf.
  stamp(18, 20, scarf, ['.000..', '04330.', '.0430.', '..0430', '..0320', '...00.'])
  stamp(9, 18, scarf, [
    '.000000000000.',
    '03444433333430',
    '02333433332210',
    '.001222222200.',
    '...00000000...',
  ])
  bar(12, 20, 3, scarf[4])
  dot(20, 20, lemon)
}

const hairRamps = [
  ['54282f', '8d4033', 'cb5e38', 'f38942', 'ffd276'],
  night,
  ['352435', '582838', '933849', 'd85856', 'ff9880'],
  ['222137', '36304b', '4e486b', '71669a', '9f9ac9'],
  ['793a32', 'b0603b', 'e6a147', 'ffd974', 'fff0a6'],
  ['362640', '543655', '85507b', 'ac6d9b', 'f2a8bb'],
]
const looks = [
  ['trail', pine, brick, skin],
  ['sound', sky, honey, tan],
  ['bloom', rose, pine, skin],
  ['read', aqua, honey, skin],
  ['port', sky, brick, tan],
  ['star', iris, amber, skin],
]

function person(p, index, blink, walk, joy) {
  const { box, bar, dot, solid, stamp, star } = p
  const [type, cloth, scarf, face] = looks[index],
    hair = hairRamps[index]
  const trail = type === 'trail',
    sound = type === 'sound',
    bloom = type === 'bloom'
  const read = type === 'read',
    port = type === 'port',
    magical = type === 'star'
  if (trail || bloom || magical) {
    // Side locks and a back layer around the shoulders.
    solid(4, 7, 24, [7, 4, 2, 2, 1, 1, 1, 1, 1, 2, 2, 1, 1, 0, 0, 1, 3, 5], hair, 1)
    if (bloom)
      for (const x of [3, 22]) {
        solid(x, 15, 7, [2, 1, 0, 0, 1, 1, 0, 1, 1, 2], hair)
        bar(x + 1, 20, 5, pine[2])
        dot(x + 2, 20, lemon)
      }
  }
  if (trail || port) solid(4, 19, 11, [3, 1, 1, 0, 0, 0, 0, 1, 2], cocoa, 2)
  clothes(p, cloth, scarf, trail || port ? 'pack' : bloom ? 'skirt' : magical ? 'robe' : 'coat', walk, face)
  solid(5, 3, 22, [7, 4, 2, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 1, 2, 4, 7], hair, 2)
  const extra = sound ? 1 : 0
  solid(6, 7, 20, [5, 3, 2, 1, 1, 1, 1, 0, 0, 0, 1, 2, 4, 6], face)
  for (const x of [6, 24]) {
    box(x, 13, 2, 4, ink)
    box(x + (x === 6 ? 1 : 0), 14, 1, 2, face[2])
  }
  // Rounded hairline, highlighted fringe and a couple of individual strands.
  for (let i = 0; i < 18; i++) {
    const x = 7 + i
    const fringe = [
      [15, 12, 12, 10, 11, 10, 9, 9, 8, 9, 10, 10, 11, 10, 11, 12, 13, 16],
      [13, 12, 11, 11, 10, 11, 11, 10, 9, 8, 10, 10, 11, 10, 11, 10, 12, 14],
      [16, 12, 11, 10, 10, 10, 11, 10, 9, 10, 11, 11, 10, 10, 10, 11, 13, 16],
      [14, 11, 10, 10, 9, 9, 11, 10, 10, 9, 10, 9, 8, 9, 9, 10, 11, 13],
      [13, 11, 10, 9, 9, 10, 10, 9, 10, 11, 10, 10, 10, 9, 9, 11, 11, 14],
      [16, 13, 11, 10, 9, 9, 10, 10, 9, 9, 10, 9, 8, 9, 9, 10, 13, 16],
    ][index][i]
    const top = i === 0 || i === 17 ? 8 : 7
    box(x, top, 1, fringe - top, hair[i > 12 ? 1 : 2])
    dot(x, fringe, hair[0])
    if (i > 0 && i < 17) dot(x, fringe + 1, face[i > 11 ? 1 : 2])
  }
  bar(9, 7, 4, hair[3])
  bar(14, 6, 3, hair[4])
  bar(7, 10, 2, hair[3])
  dot(8, 9, hair[4])
  bar(18, 8, 2, hair[3])
  eyes(p, 12 + extra, 4, blink, cloth[2], blush, joy)
  bar(15, 17 + extra, 2, face[0])
  if (joy) bar(15, 18 + extra, 2, white)
  if (trail) {
    // A tilted forest beret and an enamel leaf pin.
    solid(
      4,
      1,
      24,
      [
        [9, 6],
        [6, 4],
        [4, 3],
        [2, 2],
        [1, 1],
        [0, 2],
        [0, 3],
        [1, 6],
        [4, 11],
      ],
      pine,
      2,
    )
    bar(11, 3, 5, pine[3])
    bar(9, 4, 3, pine[4])
    bar(6, 6, 7, pine[2])
    bar(15, 6, 6, pine[0])
    stamp(19, 3, honey, ['..00.', '.0450', '04530', '0340.', '.00..'])
    dot(18, 8, lemon)
    dot(23, 13, hair[3])
  } else if (sound) {
    for (const x of [6, 10, 14, 18, 22]) {
      solid(x - 1, x === 14 ? 1 : 3, 7, [2, 1, 0, 0, 0, 1, 2], hair, 2)
      bar(x + 1, x === 14 ? 2 : 4, 2, hair[3])
    }
    for (const x of [4, 8, 12, 16, 20, 23]) solid(x, 6 + (x % 3), 5, [2, 1, 0, 0, 1, 2], hair, 2)
    for (const x of [3, 24]) {
      solid(x, 10, 5, [1, 0, 0, 0, 0, 0, 0, 1], honey, 2)
      box(x + 1, 12, 3, 4, sky[0])
      bar(x + 1, 13, 2, sky[3])
      dot(x + 2, 15, lemon)
      box(x + 1, 8, 2, 3, honey[2])
    }
    bar(21, 18, 5, ink)
    bar(20, 17, 3, ink)
  } else if (bloom) {
    solid(6, 0, 9, [3, 1, 0, 0, 0, 1, 2, 4], hair, 2)
    bar(8, 2, 3, hair[3])
    bar(6, 6, 5, pine[2])
    for (const [x, y] of [
      [23, 6],
      [20, 8],
    ]) {
      box(x - 1, y - 2, 3, 5, rose[1])
      box(x - 2, y - 1, 5, 3, rose[1])
      box(x, y - 1, 1, 3, white)
      bar(x - 1, y, 3, white)
      dot(x, y, honey[2])
    }
    bar(9, 8, 3, hair[4])
    dot(8, 20, honey[3])
  } else if (read) {
    // Wavy side part and amber spectacles.
    solid(
      5,
      1,
      22,
      [
        [11, 6],
        [7, 3],
        [4, 2],
        [2, 1],
        [1, 1],
        [0, 0],
        [1, 1],
        [2, 3],
        [3, 9],
      ],
      hair,
      2,
    )
    bar(11, 5, 5, hair[3])
    bar(14, 4, 4, hair[2])
    bar(8, 6, 3, hair[4])
    bar(19, 5, 2, hair[3])
    for (const x of [8, 17]) {
      bar(x + 1, 11, 5, ink)
      bar(x + 1, 17, 5, ink)
      box(x, 12, 1, 5, ink)
      box(x + 6, 12, 1, 5, ink)
      bar(x + 1, 12, 2, white)
      bar(x + 2, 17, 3, cocoa[1])
    }
    bar(15, 13, 2, ink)
    dot(22, 11, honey[4])
    stamp(17, 23, cocoa, ['.00000', '077330', '033320', '047320', '.0000.'])
  } else if (port) {
    // Cap with short brim and a two-tone badge.
    solid(5, 0, 22, [9, 6, 4, 2, 1, 1, 0, 0, 0, 1], sky, 2)
    bar(12, 3, 4, sky[4])
    bar(9, 5, 3, sky[3])
    bar(4, 8, 20, ink)
    bar(3, 9, 15, sky[0])
    bar(4, 10, 9, ink)
    stamp(18, 3, honey, ['.000.', '04660', '03740', '.030.', '..0..'])
    for (let i = 0; i < 3; i++) bar(22, 10 + 2 * i, 2 - (i % 2), hair[3])
  } else {
    solid(4, 2, 24, [8, 5, 3, 2, 1, 1, 0, 0, 1, 1, 2, 3, 5], hair, 2)
    // Reveal the face under the two curtain bangs.
    for (let x = 9; x <= 22; x++) {
      const y = 10 + Math.floor(Math.abs(x - 15) / 4)
      box(x, y, 1, 15 - y, face[3])
      dot(x, y, face[2])
    }
    eyes(p, 12, 4, blink, iris[3], blush, joy)
    stamp(4, 0, iris, [
      '..........0000..',
      '........00443300',
      '......0044433320',
      '.....04333333210',
      '...004333233210.',
      '..04333332322100',
      '.043344444444432',
      '0442222222222222',
      '0000000000000000',
    ])
    bar(20, 5, 2, iris[3])
    bar(20, 6, 4, honey[3])
    bar(20, 7, 5, ink)
    bar(20, 8, 7, ink)
    star(10, 5)
    dot(14, 3, white)
    star(23, 11)
    star(16, 23)
  }
}

// Town residents have their own outfits, features and accessories.
const residents = [
  [amber, aqua, brick],
  [cocoa, brick, honey],
  [honey, sky, brick],
  [ice, iris, rose],
  [ice, pine, honey],
  [aqua, rose, honey],
]
function animal(p, index, blink, walk, joy) {
  const { solid, stamp, box, bar, dot, star, leaf } = p
  const [coat, jacket, scarf] = residents[index]
  const fox = index === 0,
    bandit = index === 1,
    chick = index === 2,
    arctic = index === 3,
    panda = index === 4,
    mint = index === 5
  if (fox || bandit || arctic) {
    solid(
      0,
      16,
      12,
      [
        [2, 9],
        [1, 7],
        [0, 5],
        [0, 3],
        [0, 2],
        [0, 1],
        [0, 0],
        [1, 0],
        [1, 0],
        [2, 1],
        [3, 2],
        [5, 3],
      ],
      coat,
    )
    if (bandit) {
      for (let i = 0; i < 4; i++) {
        box(i + 1, 19 + Math.floor(i / 2), 1, 2, night[1])
        box(i + 2, 23 + (i % 2), 1, 2, night[1])
      }
    } else {
      bar(1, 19, 4, white)
      bar(1, 20, 2, white)
      dot(3, 21, white)
      bar(3, 24, 4, coat[2])
    }
  }
  if (mint) {
    for (const x of [1, 21])
      stamp(x, 16, aqua, [
        '.00.......',
        '054000....',
        '04444300..',
        '054343330.',
        '.04323320.',
        '..022310..',
        '...0000...',
      ])
  }
  clothes(
    p,
    jacket,
    scarf,
    bandit || panda ? 'pack' : arctic ? 'skirt' : mint ? 'robe' : 'coat',
    walk,
    coat,
  )
  if (fox || arctic) {
    for (let side = 0; side < 2; side++) {
      const ear = [
        '00.......',
        '0400.....',
        '05430....',
        '046430...',
        '0477430..',
        '04687430.',
        '037883320',
        '023333320',
        '.0211110.',
        '..00000..',
      ]
      stamp(side ? 19 : 4, 1, coat, side ? ear.map((l) => [...l].reverse().join('')) : ear)
      if (fox) bar(side ? 25 : 5, 2, 2, ink)
    }
  } else if (bandit || panda) {
    for (const x of [3, 20]) {
      solid(x, 3, 9, [3, 1, 1, 0, 0, 0, 1, 1, 3], night, 2)
      bar(x + 3, 5, 3, night[3])
      bar(x + 2, 6, 3, night[2])
    }
  } else if (mint) {
    for (const x of [0, 23]) {
      solid(x, 6, 9, [3, 1, 0, 0, 1, 2, 1, 0, 1, 2, 3], rose, 2)
      bar(x + 2, 9, 5, rose[4])
      bar(x + 3, 13, 4, rose[3])
      solid(x === 0 ? 6 : 20, 3, 6, [2, 1, 1, 0, 0, 0, 0, 1], honey)
    }
  }
  solid(4, 5, 24, [8, 5, 4, 3, 2, 2, 1, 1, 1, 0, 0, 1, 2, 4, 6, 9], coat)
  if (fox || arctic) {
    for (let i = 0; i < 20; i++) {
      const cut = [14, 14, 13, 13, 13, 14, 14, 15, 15, 14][i > 9 ? 19 - i : i]
      const base = [16, 17, 17, 18, 18, 19, 19, 19, 20, 20][i > 9 ? 19 - i : i]
      box(i + 6, cut, 1, base - cut, arctic ? ice[4] : white)
    }
    for (const x of [7, 19]) bar(x, 10, 4, white)
    bar(10, 8, 4, coat[4])
    dot(15, 7, white)
    if (arctic) {
      stamp(19, 6, rose, ['.00..00.', '04400440', '03466320', '02477320', '.003300.', '..0..0..'])
      star(8, 23)
    } else {
      stamp(13, 22, honey, ['.0000.', '046630', '034320', '.0110.'])
    }
  } else if (bandit || panda) {
    for (const x of [6, 17]) {
      for (let i = 0; i < 7; i++) {
        const offset = [3, 1, 1, 0, 0, 1, 2][i],
          shift = bandit ? (x === 6 ? -1 : 1) : 0
        bar(x + offset + shift, 10 + i, 9 - 2 * offset, night[i >= 5 ? 2 : 1])
      }
      if (bandit) bar(x + 2, 10, 4, ice[3])
    }
    if (bandit) {
      for (const x of [3, 24]) {
        solid(x, 10, 5, [2, 1, 0, 0, 0, 0, 1, 2], aqua, 2)
        box(x + 1, 13, 3, 2, lemon)
      }
      bar(13, 16, 6, white)
      bar(12, 17, 8, white)
      bar(13, 18, 6, white)
    } else {
      leaf(10, 0)
      bar(13, 6, 4, pine[2])
      dot(23, 25, pine[4])
    }
  } else if (chick) {
    solid(
      6,
      1,
      20,
      [
        [9, 6],
        [6, 4],
        [4, 3],
        [1, 1],
        [0, 0],
        [1, 2],
        [3, 4],
      ],
      ice,
    )
    bar(10, 6, 12, sky[1])
    bar(12, 7, 8, ink)
    star(15, 4, honey[2])
    for (const x of [9, 19]) bar(x, 23, 4, ice[4])
    stamp(13, 21, brick, ['.0000.', '043320', '.0430.', '..20..'])
  } else {
    for (const x of [12, 15, 18]) {
      dot(x, 10, coat[4])
      dot(x + 1, 11, coat[3])
    }
    leaf(11, 0)
    star(23, 22)
  }
  eyes(p, 12, 4, blink, chick ? brick[1] : sky[3], blush, joy)
  if ((panda || bandit) && !blink && !joy) {
    for (const x of [10, 20]) {
      bar(x - 1, 13, 2, white)
      dot(x, 12, white)
      bar(x, 15, 2, sky[3])
    }
  }
  if (chick) stamp(12, 15, amber, ['..0000..', '.044330.', '03222220', '.000000.'])
  else if (mint) {
    bar(14, 17, 4, ink)
    dot(13, 16, ink)
    dot(18, 16, ink)
  } else {
    bar(14, 15, 4, ink)
    bar(15, 16, 2, ink)
    dot(14, 17, chestnut)
    dot(17, 17, chestnut)
  }
}

// Collectible companions are shorter than the travellers. All variants use
// the pocket sprite's silhouette and palette, including its accent colour.
function companion(p, { kind, coat, trim }, blink, walk, joy) {
  const { box, dot, bar, solid, stamp, star, leaf } = p
  const fur = coats[coat],
    accent = trimColors[trim]
  const rabbit = kind === 'lop',
    owl = kind === 'hoot',
    dragon = kind === 'drake',
    seed = kind === 'sprout'
  const whale = kind === 'cloud',
    bot = kind === 'orbit',
    cat = kind === 'cat',
    mushroom = kind === 'cap'
  const cream = ['a55b50', 'da886c', 'ffbc8d', 'ffe6b3', 'fff8d7']
  const cap = mushroom ? 3 : 0
  // Feet and back layers, then the lighter belly.
  if (cat) {
    stamp(21, 16, fur, [
      '......000..',
      '.....04430.',
      '.....05430.',
      '......0320.',
      '......0430.',
      '.....04430.',
      '...004330..',
      '00043320...',
      '0322220....',
      '000000.....',
    ])
  }
  if (whale) {
    solid(4, 17, 24, [9, 6, 5, 4, 4, 5, 6, 8, 9], fur, 2)
    for (const x of [7, 16]) solid(x, 23, 9, [3, 1, 0, 0, 1, 2, 3], fur, 3)
  } else {
    for (let i = 0; i < 2; i++) {
      const x = 8 + i * 9,
        y = 26 - (i === walk ? 1 : 0)
      solid(x, y, 7, [2, 1, 0, 0, 0, 2], owl ? honey : fur, 2)
      bar(x + 2, y + 3, 3, owl ? honey[3] : fur[4])
    }
    solid(7, 16, 18, [7, 4, 3, 2, 1, 1, 1, 1, 1, 1, 2, 3, 5], fur)
    if (!bot) {
      for (let i = 0; i < 7; i++) {
        const n = [3, 2, 1, 0, 0, 1, 2][i]
        bar(11 + n, 21 + i, 10 - n * 2, i > 5 ? cream[3] : cream[4])
      }
    }
  }
  if (dragon) {
    for (let i = 0; i < 2; i++) {
      const wing = [
        '.000.....',
        '053300...',
        '04333300.',
        '043222320',
        '034032210',
        '020.03210',
        '00..0100.',
        '....00...',
      ]
      stamp(i ? 23 : 0, 17, accent, i ? wing.map((l) => [...l].reverse().join('')) : wing)
    }
  }
  if (!whale) {
    for (let i = 0; i < 2; i++) {
      const x = (owl ? 4 : 6) + (owl ? 17 : 14) * i
      solid(x, 18, owl ? 7 : 6, [2, 1, 0, 0, 0, 0, 1, 1, 2], fur, owl ? 2 : 3)
      if (owl) {
        bar(x + 1, 23, 3, fur[3])
        dot(x + 2, 25, fur[3])
      }
      if (bot || mushroom) bar(x + 1, 24, 4, accent[2])
    }
  }
  // Small signature details at the collar.
  if (bot) {
    stamp(12, 21, accent, ['.000000.', '04433330', '03122130', '03155130', '03122130', '.000000.'])
  } else {
    solid(8, 17 + cap, 16, [3, 1, 1, 1, 3, 5], accent, 2)
    bar(12, 20 + cap, 7, accent[3])
    if (rabbit || whale || dragon || cat) {
      stamp(18, 19, accent, ['.000..', '04330.', '.0430.', '.04330', '..0330', '...00.'])
      stamp(13, 20, honey, ['.000.', '04630', '03330', '01210', '.000.'])
    } else if (mushroom) {
      stamp(11, 22, accent, ['.00....00.', '0443003440', '0333773330', '0122002210', '.00....00.'])
    } else if (seed) {
      leaf(11, 20)
    } else {
      bar(13, 23, 2, fur[2])
      bar(17, 23, 2, fur[2])
      bar(15, 25, 2, fur[2])
    }
  }
  if (rabbit) {
    for (let side = 0; side < 2; side++) {
      const x = side ? 19 : 5
      solid(x, 0, 8, [3, 2, 1, 1, 0, 0, 0, 0, 1, 1, 2], fur)
      box(x + 3, 2, 2, 7, rose[2])
      box(x + 2, 4, 3, 4, rose[3])
      dot(x + 3, 3, white)
    }
  } else if (cat || owl) {
    const ear = [
      '00.......',
      '0400.....',
      '05430....',
      '043330...',
      '04ff330..',
      '043ff330.',
      '043333330',
      '022222220',
      '.0000000.',
    ]
    for (let side = 0; side < 2; side++) {
      stamp(
        side ? 18 : 5,
        owl ? 2 : 3,
        fur,
        ear.map((line) => (side ? [...line].reverse().join('') : line).replaceAll('f', owl ? '2' : '8')),
      )
    }
  } else if (dragon) {
    solid(12, 0, 8, [3, 2, 2, 1, 1, 0, 0, 0], honey)
    for (const x of [4, 21]) {
      solid(x, 3, 7, [2, 1, 1, 0, 0, 0, 1, 1], fur)
      bar(x + 2, 5, 3, honey[3])
      bar(x + 2, 6, 3, honey[2])
    }
  } else if (bot) {
    box(14, 2, 4, 5, ink)
    box(15, 3, 2, 3, sky[3])
    solid(12, 0, 8, [3, 1, 0, 0, 1, 3], accent)
    bar(14, 2, 3, white)
    for (const x of [1, 25]) {
      solid(x, 10, 6, [2, 1, 0, 0, 0, 0, 0, 1, 2], accent, 2)
      box(x + 2, 12, 2, 4, accent[4])
    }
  } else if (whale) {
    stamp(8, 0, sky, [
      '....00....00....',
      '...0460..0640...',
      '..043020020340..',
      '...00.0404.00...',
      '......0340......',
      '..0....040...00.',
      '.040...030..030.',
      '..0....000...0..',
    ])
  } else if (seed) {
    leaf(10, 0)
    box(14, 5, 2, 3, pine[1])
  }
  if (bot) {
    solid(4, 5, 24, [6, 3, 2, 1, 0, 0, 0, 0, 0, 0, 0, 0, 1, 2, 4, 7], fur, 3)
    solid(6, 9, 20, [3, 1, 0, 0, 0, 0, 0, 1, 3], night, 1)
    bar(9, 10, 14, sky[0])
    bar(10, 7, 7, white)
    for (const x of [10, 19]) {
      if (!blink && !joy) {
        box(x, 12, 3, 4, '57c7cc')
        box(x, 12, 2, 3, 'c5fcdf')
        dot(x, 12, white)
      } else {
        bar(x, 14, 3, '8afbd2')
        if (joy) {
          dot(x, 15, white)
          dot(x + 2, 15, white)
        }
      }
    }
    bar(15, 15, 2, '8afbd2')
    dot(21, 8, accent[2])
    dot(23, 8, honey[3])
    return
  }
  if (mushroom) {
    solid(6, 10, 20, [6, 4, 2, 1, 1, 1, 0, 0, 0, 1, 2, 4, 6], cream, 4)
    solid(2, 1, 28, [10, 7, 5, 4, 3, 2, 1, 1, 0, 0, 0, 0, 1, 3], fur)
    for (const [x, y] of [
      [9, 8],
      [21, 6],
      [15, 4],
    ]) {
      bar(x - 1, y - 2, 3, white)
      box(x - 2, y - 1, 5, 3, ice[3])
      bar(x - 1, y + 2, 3, ice[2])
    }
    bar(4, 12, 24, fur[1])
    bar(7, 11, 4, fur[2])
    bar(18, 11, 6, fur[2])
    star(25, 10)
    eyes(p, 15, 4, blink, fur[2], blush, joy)
    bar(15, 19, 2, chestnut)
    return
  }
  const top = seed || whale ? 6 : 5
  solid(4, top, 24, [8, 5, 3, 2, 2, 1, 1, 0, 0, 0, 0, 1, 2, 4, 6, 9], fur)
  bar(10, top + 2, 5, fur[4])
  bar(9, top + 3, 2, white)
  dot(16, top + 2, white)
  if (whale) {
    for (const x of [1, 23]) {
      solid(x, 15, 8, [2, 1, 0, 0, 1, 2], fur)
    }
  }
  if (owl || rabbit || seed) {
    for (let j = 0; j < 2; j++) {
      const center = 11 + 9 * j
      for (let i = 0; i < 9; i++) {
        const n = [3, 2, 1, 0, 0, 0, 1, 2, 3][i]
        bar(center - 5 + n, top + 5 + i, 10 - n * 2, i === 8 ? cream[3] : cream[4])
      }
    }
  } else {
    for (let i = 0; i < 5; i++) {
      const n = [4, 2, 0, 2, 4][i]
      bar(8 + n, top + 10 + i, 16 - n * 2, i === 4 ? cream[3] : cream[4])
    }
  }
  if (owl) {
    for (const x of [6, 16]) {
      bar(x + 3, 9, 4, ink)
      bar(x + 2, 10, 2, ink)
      bar(x + 6, 10, 2, ink)
      box(x + 1, 11, 1, 5, ink)
      box(x + 8, 11, 1, 5, ink)
      bar(x + 2, 16, 2, ink)
      bar(x + 6, 16, 2, ink)
      bar(x + 3, 17, 4, ink)
      bar(x + 2, 10, 2, white)
    }
    bar(15, 11, 2, ink)
    star(24, 9)
  } else if (cat) {
    for (const x of [12, 15, 18]) box(x, 7, 2, x === 15 ? 4 : 2, fur[1])
    for (const x of [3, 25]) {
      bar(x, 15, 4, ink)
      bar(x, 17, 4, ink)
    }
  } else if (dragon) {
    for (const x of [12, 15, 18]) {
      bar(x, 9, 2, fur[4])
      dot(x, 10, white)
    }
  } else if (seed) {
    star(22, 8, honey[3])
    dot(24, 6, white)
  }
  eyes(p, top + 6, 4, blink, accent[1], blush, joy)
  if (owl) stamp(14, 14, honey, ['.00.', '0430', '.20.', '.0..'])
  else if (whale || dragon || seed) {
    bar(14, top + 12, 4, ink)
    dot(13, top + 11, ink)
    dot(18, top + 11, ink)
    if (dragon) for (const x of [14, 17]) dot(x, top + 10, fur[1])
  } else {
    bar(15, top + 10, 2, ink)
    dot(14, top + 11, ink)
    dot(17, top + 11, ink)
  }
}

// Draw a native design or an indexed grid. Only exact legacy matches get
// the hand-illustrated 32 px layers. Other old grids stay at their native size.
export function portraitPixels(id, blink = false, walk = -1, joy = false) {
  const design = designOf(id)
  if (design) return characterPixels(design, blink, walk, joy)
  if (id.length > 256) {
    const { pixels, colors } = gridOf(id)
    return [...pixels].map((v) => (v === '0' ? null : colors[symbols.indexOf(v) - 1]))
  }
  const key = sprite(id)
  const index = residentsByPixel.get(key)
  const p = canvas()
  if (index !== undefined) {
    if (index < 6) person(p, index, blink, walk, joy)
    else animal(p, index - 6, blink, walk, joy)
  } else {
    const style = styleOf(key)
    if (!style) return null
    companion(p, style, blink, walk, joy)
  }
  return p.pixels
}

const swatches = [
  'peach',
  'mint',
  'sky',
  'peach',
  'iris',
  'mint',
  'peach',
  'iris',
  'sun',
  'iris',
  'peach',
  'iris',
]
export function cardColor(id) {
  const style = styleOf(id)
  if (style) return swatches[style.coat]
  return presets.includes(id) ? id : 'sky'
}
const samples = { lop: 7, sprout: 1, hoot: 6, drake: 5, cloud: 2, orbit: 11, cat: 0, cap: 10 }
export const gallery = Object.entries(samples).map(
  ([name, index]) => [...companions].find(([, s]) => s.kind === name && s.coat === index)[0],
)
