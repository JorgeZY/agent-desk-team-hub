// Executed against the same virtual module tree the Hub serves, without a browser.
import assert from 'node:assert/strict'
import { fields, lookKey, pocket, encodeAvatar, avatarData, symbols, validAvatar } from './avatar.mjs'
import catalogue from './looks.mjs'
import { portraitPixels, cardColor } from './portraits.js'
import { inspirations, labels, prompt } from './looks.js'
import { parsePortrait, exportPortrait } from './avatar-file.js'
import { portraits, sprite } from './sprites.js'

const { portrait } = await import(process.argv[2])
const images = new Map()
function verify(key) {
  assert(validAvatar(key))
  const data = avatarData(key)
  assert.equal(encodeAvatar(data), key)
  assert.equal(parsePortrait(JSON.stringify(data)), key)
  const cli = portrait(data)
  assert.equal(cli.key, key)
  assert.equal(cli.description.preview.split('\n').length, 16)
  assert.equal(cardColor(key), 'sky')
  images.set(key, pocket(key))
}

assert.equal(catalogue.body.length, 16)
assert(catalogue.body.every((row) => row.length === 16))
for (const [k, variants] of Object.entries(catalogue.layers)) {
  for (const [name, [x, y, rows]] of Object.entries(variants)) {
    assert(fields[k].includes(name))
    assert(rows.length + y <= 16 && rows.every((row) => row.length + x <= 16))
  }
}
for (const [k, choices] of Object.entries(fields)) {
  assert.equal(labels[k].length, choices.length + 1)
  assert.equal(new Set(choices).size, choices.length)
  for (const v of choices) {
    const key = lookKey({ [k]: v })
    const pixels = portraitPixels(key)
    assert.equal(pixels.length, 4096)
    assert(pixels.every((p) => p === null || /^[a-f0-9]{6}$/.test(p)))
    assert(pixels.filter(Boolean).length > 1150)
    assert(new Set(pixels).size >= 20)
    assert.notDeepEqual(pixels, portraitPixels(key, true))
    assert.notDeepEqual(pixels, portraitPixels(key, false, 0))
    assert.notDeepEqual(pixels, portraitPixels(key, false, -1, true))
    // Native detail at odd coordinates, not a 32x32 drawing with doubled pixels.
    assert(pixels.some((p, i) => i % 2 && p !== pixels[i - 1]))
    verify(key)
  }
}
const samples = [0, 1, 2].flatMap((round) => inspirations(round))
assert.equal(new Set(samples.slice(0, 12).map((s) => s.avatar)).size, 12)
assert.equal(new Set(samples.slice(12).map((s) => s.avatar)).size, 6)
for (const { avatar } of samples) {
  assert.equal(exportPortrait(avatar).format, 'agent-desk-look-v1')
  verify(avatar)
}
assert(prompt('example', 'design').includes('agent-desk-look-v1'))
for (const { avatar } of portraits) {
  const data = exportPortrait(avatar)
  assert.equal(data.format, 'agent-desk-32-v1')
  assert.equal(data.pixels.length, 32)
  assert.deepEqual(portraitPixels(encodeAvatar(data)), portraitPixels(avatar))
  assert.equal(parsePortrait(JSON.stringify(data)), avatar)
  data.pixels[0] = '1' + data.pixels[0].slice(1)
  assert.notEqual(parsePortrait(JSON.stringify(data)), avatar)
  assert.equal(parsePortrait(sprite(avatar)), sprite(avatar))
}
for (const side of [32, 64]) {
  assert(prompt('example', String(side)).includes('agent-desk-' + side + '-v1'))
  const grid = '0800'.repeat((side * side) / 4)
  assert.equal(parsePortrait(grid), grid)
  assert.equal(parsePortrait('```json\n' + JSON.stringify({ pixels: grid }) + '\n```'), grid)
  verify(grid)
  const pixels = symbols.repeat((side * side) / 64)
  const palette = Array.from({ length: 63 }, (_, i) =>
    (((i + 2) * 143587) % 16777216).toString(16).padStart(6, '0'),
  )
  const id = encodeAvatar({ pixels, palette })
  const actual = portraitPixels(id)
  assert.equal(actual.length, side * side)
  assert.deepEqual(actual.slice(0, 64), [null, ...palette])
  assert.deepEqual(portraitPixels(id, true), actual)
  assert.deepEqual(exportPortrait(id).palette, palette)
  verify(id)
  // Shadows/highlights with equal votes always use the same tie break.
  verify('1745'.repeat((side * side) / 4))
  assert.equal(pocket('12'.repeat((side * side) / 2)), '1'.repeat(256))
}
verify(('1' + '0'.repeat(511)).repeat(8))
assert.equal(pocket('01'.repeat(2048) + '~fffefa'), '8'.repeat(256))
const design = {
  hair: 'waves',
  color: 'violet',
  coat: 'navy',
  scarf: 'amber',
  hat: 'stars',
  glasses: 'round',
  item: 'star',
  outfit: 'cape',
}
assert.equal(lookKey(design), 'look1-270807132')
for (const bad of [
  null,
  3,
  {},
  { design: {} },
  { design: { hair: '<script>' } },
  { design: { hair: 1 } },
  { design: { memo: 'secret' } },
  { design, pixels: '01'.repeat(512) },
  { design, palette: ['123456'] },
  { format: 'other', design },
  { pixels: '00'.repeat(512) },
  { pixels: '11'.repeat(2048) },
  { pixels: '1'.repeat(7) + '0'.repeat(1017) },
  { pixels: ['00'.repeat(16)] },
  { pixels: Array(32).fill('1'.repeat(31)) },
  { pixels: '01'.repeat(2048), format: 'agent-desk-32-v1' },
  { pixels: '0z'.repeat(512) },
  { pixels: '01'.repeat(128), palette: ['123456'] },
  { pixels: '0_'.repeat(512), palette: ['123456'] },
  { pixels: '01'.repeat(512), palette: ['#fffffa'] },
  { pixels: '01'.repeat(512), palette: Array(64).fill('123456') },
]) {
  assert.throws(() => encodeAvatar(bad))
  assert.throws(() => parsePortrait(JSON.stringify(bad)))
  assert.throws(() => portrait(bad))
}
for (const key of [
  'look1-000',
  'look1-999999999',
  '01'.repeat(512) + '~',
  '01'.repeat(2048) + '~000000~123456',
]) {
  assert(!validAvatar(key))
}
assert.throws(() => parsePortrait(' '.repeat(16385)))
console.log(JSON.stringify(Object.fromEntries(images)))
