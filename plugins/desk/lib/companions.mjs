// Compact patterns shared by the offline Claude plugin and TeamHub. Each is
// a complete 16 × 16 portrait on the Desk. The town can also draw its 32 px
// counterpart when every pixel matches. There is no hidden metadata in a file.
// s m h = shadow, coat and highlight. x y = trim and trim shadow.
const tiles = {
  lop: [
    '00110000',
    '01hh1000',
    '01mf1000',
    '01mf1111',
    '01mmhhh8',
    '01mhhmmm',
    '1hmm7777',
    '1hm71877',
    '1mm71177',
    '1sff7771',
    '01sm7777',
    '0011ssmm',
    '01h1yxxx',
    '01mmyx77',
    '001hh117',
    '00011111',
  ],
  sprout: [
    '00000000',
    '00111000',
    '0019a110',
    '0001a9a1',
    '00001111',
    '0011h8hh',
    '01hhmmmm',
    '1hhmmmmm',
    '1hm71877',
    '1mm71177',
    '1sff7771',
    '01sm7777',
    '01hsxyxx',
    '1hmmxy77',
    '01ms71ss',
    '00111011',
  ],
  hoot: [
    '00000000',
    '01100000',
    '01m11111',
    '01hmhhmm',
    '01hmsmmx',
    '1m17771s',
    '1s781771',
    '1s711771',
    '01s77714',
    '01hm1166',
    '1mmmyxxx',
    '1sm117h7',
    '1ssm77h7',
    '01ssm777',
    '00114411',
    '00001100',
  ],
  drake: [
    '00000011',
    '00110016',
    '0016111m',
    '001xhmhm',
    '01hm88mm',
    '01hmmmmm',
    '1hmm18mm',
    '1hmm1177',
    '01sf7771',
    '011s7777',
    '1mx1sshh',
    '1sx1xyx6',
    '01s1hm77',
    '001hms77',
    '01mss11s',
    '00111001',
  ],
  cloud: [
    '00001110',
    '00018c10',
    '00000100',
    '00000001',
    '00001111',
    '0011hm88',
    '01hmhmmm',
    '01hm18mm',
    '1hmm11mm',
    '1ssff771',
    '01mmm777',
    '001ss777',
    '0001yxxx',
    '001mc1ss',
    '00011011',
    '00000000',
  ],
  orbit: [
    '00000011',
    '0000001x',
    '00000001',
    '00011111',
    '001h888h',
    '01hm1111',
    '1x1bcccc',
    '1y1bc88b',
    '1x1bb99b',
    '0111bbbb',
    '001h1111',
    '00011ssm',
    '001m1xx1',
    '01hm1m1x',
    '00111hm1',
    '00001111',
  ],
  cat: [
    '00000000',
    '00100000',
    '001x1111',
    '001fxhmm',
    '01hmmmmh',
    '01mmsssm',
    '1hmm18mm',
    '1mmm1177',
    '1sff7771',
    '01s77777',
    '0011msmm',
    '0001yxx6',
    '001m1hx7',
    '01hmm177',
    '001s771s',
    '00011101',
  ],
  cap: [
    '00000111',
    '00011hmh',
    '001m8hhm',
    '01hh8mms',
    '01mmsmh8',
    '1msmmmmm',
    '1smm1111',
    '01117777',
    '00171877',
    '00171177',
    '0017f771',
    '0001x77x',
    '001xyxxx',
    '01m71177',
    '001s7y1m',
    '00011011',
  ],
}
// Paired values give the pocket sprites several levels of contrast even on
// the stock 16-colour panel. Browser shades use this same selection.
const coats = ['456', 'a97', 'dc8', '3f7', 'de8', 'ba9', '257', 'c87', '367', '2dc', '358', 'be8']
const trims = ['54', 'cd', '93', 'e2', 'f3', '64', '9a']
export const companions = new Map()
for (const [kind, rows] of Object.entries(tiles)) {
  const half = rows.map((line) => line + [...line].reverse().join('')).join('')
  for (const [coat, colors] of coats.entries()) {
    const [s, m, h] = colors
    for (const [trim, binding] of trims.entries()) {
      const [x, y] = binding
      if (x === m || x === s) continue
      const pixels = half.replace(/[smhxy]/g, (c) => ({ s, m, h, x, y })[c])
      companions.set(pixels, { kind, coat, trim })
    }
  }
}
// Recognise an unmodified 0.4 Claude plugin portrait without touching stored
// pixels. Any change to even one pixel outside the original generator grammar
// falls through to the custom renderer. The Desk always uses the original grid.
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

function classic(pixels) {
  if (pixels.slice(176, 192) !== '0001111111111000') return null
  const s = pixels[163],
    m = pixels[164],
    h = pixels[77]
  const old = ['456', 'a97', 'dc8', '3f7', 'de8', 'ba9', 'be8', '257', 'c87'].indexOf(s + m + h)
  if (old === -1) return null
  const line = (row) => row + [...row].reverse().join('')
  for (const [trim, a] of [...'4569cef'].entries()) {
    if (a === m || a === s) continue
    const values = { s, m, h, a }
    const pack = (rows) =>
      rows
        .map(line)
        .join('')
        .replace(/[smha]/g, (c) => values[c])
    const top = tops.findIndex((rows) => pack(rows) === pixels.slice(0, 64))
    if (top < 0) continue
    const center = pack(['01hmmmmm', '1hm77777'])
    if (
      ![2, 19, 20].some(
        (pos) => center.slice(0, pos) + '8' + center.slice(pos + 1) === pixels.slice(64, 96),
      )
    )
      continue
    if (pack(['001smmmm']) !== pixels.slice(160, 176)) continue
    if (!faces.some((rows) => pack(rows) === pixels.slice(96, 160))) continue
    if (!bodies.some((rows) => pack(rows) === pixels.slice(192))) continue
    return {
      kind: ['cat', 'lop', 'orbit', 'sprout', 'drake', 'orbit'][top],
      coat: [0, 1, 2, 3, 4, 5, 11, 6, 7][old],
      trim: [0, 0, 5, 2, 1, 3, 4][trim],
    }
  }
  return null
}

// Both versions of the plugin use the same owner-local uniqueness rule.
export function styleOf(pixels) {
  return companions.get(pixels) ?? (pixels?.length === 256 ? classic(pixels) : null)
}
