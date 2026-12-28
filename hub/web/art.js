// Original pixel artwork. Coordinates snap to the logical pixel grid.
const ix = Math.round,
  clamp = (x) => Math.min(1, Math.max(0, x))
function rect(g, x, y, w, h, c) {
  g.fillStyle = c
  g.fillRect(ix(x), ix(y), ix(w), ix(h))
}
function line(g, x0, y0, x1, y1, c, s = 1) {
  const d = Math.max(1, ix(Math.max(Math.abs(x1 - x0), Math.abs(y1 - y0))))
  for (let i = 0; i <= d; i++) rect(g, x0 + ((x1 - x0) * i) / d, y0 + ((y1 - y0) * i) / d, s, s, c)
}
function disc(g, x, y, r, c) {
  for (let i = -r; i <= r; i++) {
    const z = ix(Math.sqrt(r * r - i * i))
    rect(g, x - z, y + i, 2 * z + 1, 1, c)
  }
}
function spark(g, x, y, col, b = 1) {
  rect(g, x - b, y, 2 * b + 1, 1, col)
  rect(g, x, y - b, 1, 2 * b + 1, col)
}
function rng(n) {
  return () => {
    n = (Math.imul(n, 1664525) + 1013904223) >>> 0
    return n / 4294967296
  }
}
function gradient(g, w, h, stops) {
  const grad = g.createLinearGradient(0, 0, 0, h)
  for (const [pos, c] of stops) grad.addColorStop(pos, c)
  rect(g, 0, 0, w, h, grad)
}
function mail(g, x, y, accent = '#c9603b', scale = 1) {
  g.save()
  g.translate(ix(x), ix(y))
  g.scale(scale, scale)
  rect(g, -7, -4, 15, 9, '#48293b')
  rect(g, -6, -5, 13, 11, '#48293b')
  rect(g, -6, -4, 13, 9, '#ffe1a1')
  rect(g, -6, -4, 13, 6, '#fff6db')
  line(g, -6, 4, -1, 0, '#de9564')
  line(g, 6, 4, 1, 0, '#de9564')
  line(g, -6, -3, 0, 1, '#944135')
  line(g, 6, -3, 0, 1, '#944135')
  rect(g, -1, 0, 3, 3, accent)
  rect(g, -1, 0, 1, 1, '#fff4bc')
  g.restore()
}
// The same sixteen palette indices are used by AI portraits and Agent Desk.
export const palette = [
  'transparent',
  '#38283e',
  '#70516b',
  '#be6964',
  '#e45632',
  '#ff9851',
  '#ffcf60',
  '#fff2ca',
  '#fffefa',
  '#8bdc94',
  '#31977b',
  '#2e5363',
  '#62c3db',
  '#6175b4',
  '#b482d5',
  '#f893ac',
]
export const presets = ['fox', 'raccoon', 'chick', 'snow', 'panda', 'mint']
export function pixelGrid(g, data, x, y, size = 1) {
  const step = size / 16
  ;[...data].forEach((c, i) => {
    if (c !== '0') {
      const a = i % 16,
        b = Math.floor(i / 16)
      rect(
        g,
        x + ix(a * step),
        y + ix(b * step),
        ix((a + 1) * step) - ix(a * step),
        ix((b + 1) * step) - ix(b * step),
        palette[parseInt(c, 16)],
      )
    }
  })
}
function drawCustom(g, x, y, data, t, options) {
  const {
    scale = 1,
    move = false,
    holding = false,
    joy = false,
    work = false,
    flip = false,
    head = false,
  } = options
  const foot = Math.floor(t / 200) % 2
  g.save()
  g.translate(ix(x), ix(y))
  g.scale(flip ? -scale : scale, scale)
  const bob = head
    ? 0
    : joy
      ? -Math.abs(ix(Math.sin(t / 177) * 2))
      : move || work
        ? -foot
        : Math.floor(t / 900) % 2
  pixelGrid(g, data, -13, -26 + bob, 26)
  if (holding) mail(g, 4, -6)
  g.restore()
}
const fur = [
  {
    mid: '#e96e30',
    top: '#ffac54',
    low: '#b4432b',
    light: '#fff0c5',
    edge: '#542738',
    eye: '#3a2431',
    cloth: '#e05931',
    trim: '#f39a51',
    cheek: '#ff9a75',
  },
  {
    mid: '#968e82',
    top: '#cac1a9',
    low: '#564e59',
    light: '#fff3d6',
    edge: '#332a40',
    eye: '#211d31',
    cloth: '#2c9d8d',
    trim: '#81e2c2',
    cheek: '#f9ad87',
  },
  {
    mid: '#f8b33f',
    top: '#ffe37c',
    low: '#d77133',
    light: '#fff2bb',
    edge: '#573137',
    eye: '#302334',
    cloth: '#6175b4',
    trim: '#b3d5ed',
    cheek: '#f98a61',
  },
]
fur.push(
  {
    mid: '#f1e0ec',
    top: '#fffbed',
    low: '#c47e9b',
    light: '#fffbf7',
    edge: '#513051',
    eye: '#402944',
    cloth: '#b54c83',
    trim: '#ff9ac1',
    cheek: '#ffa5a0',
  },
  {
    mid: '#ede5d5',
    top: '#fff5e0',
    low: '#373451',
    light: '#fffaeb',
    edge: '#31283e',
    eye: '#171728',
    cloth: '#6b66aa',
    trim: '#b099fa',
    cheek: '#f09276',
  },
  {
    mid: '#60ba8a',
    top: '#b0e686',
    low: '#227578',
    light: '#fbf8cb',
    edge: '#34304a',
    eye: '#2b2839',
    cloth: '#af5344',
    trim: '#f59945',
    cheek: '#fa9476',
  },
)
function pet(g, x, y, avatar, t, options = {}) {
  let kind = typeof avatar === 'number' ? avatar : presets.indexOf(avatar)
  if (kind < 0) {
    drawCustom(g, x, y, avatar, t, options)
    return
  }
  const variant = kind
  kind %= 3
  const {
    scale = 1,
    move = false,
    holding = false,
    joy = false,
    work = false,
    flip = false,
    head = false,
  } = options
  const p = fur[variant],
    k = p.edge,
    blink = !joy && (Math.floor(t / 130) + kind * 9) % 33 === 0
  const step = Math.floor(t / (move ? 130 : 220)),
    foot = step % 2,
    headY = head ? 1 : joy ? -Math.abs(ix(Math.sin(t / 177) * 2)) : move ? -foot : step % 9 < 4 ? -1 : 0
  g.save()
  g.translate(ix(x), ix(y))
  g.scale(flip ? -scale : scale, scale)
  const b = (a, c, w, h, l) => rect(g, a, c, w, h, l)
  if (!head) {
    b(-8, -3 + foot * move, 6, 4, k)
    b(2, -3 + (1 - foot) * move, 6, 4, k)
    b(-7, -2 + foot * move, 4, 2, p.low)
    b(3, -2 + (1 - foot) * move, 4, 2, p.low)
  }
  g.translate(0, headY)
  b(-8, -11, 16, 9, k)
  b(-7, -10, 14, 7, p.mid)
  b(-4, -10, 8, 7, p.light)
  b(-9, -11, 18, 3, k)
  b(-8, -11, 16, 2, p.cloth)
  b(-7, -10, 11, 1, p.trim)
  b(4, -9, 3, 4, p.cloth)
  b(5, -9, 1, 3, p.trim)
  if (kind === 0) {
    for (let j of [-1, 1]) {
      for (let i = 0; i < 9; i++) {
        const a = j === -1 ? -10 : -i + 10
        b(a, -27 + i, i + 1, 1, k)
        if (i > 1) b(a + 1, -27 + i, i - 1, 1, p.top)
        if (i > 3) b(j === -1 ? a + 2 : a + 1, -27 + i, i - 3, 1, variant === 3 ? '#ef9ab4' : '#ba4836')
      }
    }
    b(-8, -23, 17, 3, k)
    b(-5, -24, 10, 1, k)
    b(-4, -23, 8, 3, p.top)
    b(-9, -21, 19, 11, k)
    b(-11, -18, 23, 6, k)
    b(-12, -17, 25, 3, k)
    b(-8, -22, 17, 11, p.mid)
    b(-10, -18, 21, 6, p.mid)
    b(-11, -16, 23, 2, p.mid)
    b(-5, -22, 11, 1, p.top)
    b(-6, -21, 4, 1, p.top)
    b(-8, -20, 2, 2, p.top)
    b(7, -20, 2, 2, p.top)
    b(-11, -16, 5, 2, p.light)
    b(7, -16, 5, 2, p.light)
    b(-9, -15, 19, 3, p.light)
    b(-7, -12, 15, 2, k)
    b(-7, -13, 15, 2, p.light)
    b(-2, -16, 5, 3, p.light)
    if (variant === 3) {
      spark(g, 7, -21, '#c14676', 2)
      b(7, -21, 1, 1, '#ffdc67')
    } else {
      b(-3, -20, 2, 2, '#ca4e2d')
      b(2, -20, 2, 2, '#ca4e2d')
      b(0, -22, 1, 3, '#ffcb78')
    }
  } else if (kind === 1) {
    for (let j of [-10, 5]) {
      b(j, -24, 6, 6, k)
      b(j + 1, -25, 4, 7, k)
      b(j + 1, -23, 4, 4, p.low)
      b(j + 2, -23, 2, 3, '#edb39c')
    }
    b(-9, -22, 19, 12, k)
    b(-11, -20, 23, 8, k)
    b(-7, -24, 15, 3, k)
    b(-8, -22, 17, 11, p.mid)
    b(-10, -19, 21, 6, p.mid)
    b(-6, -23, 13, 2, p.top)
    b(-7, -21, 15, 1, p.top)
    b(-9, -16, 19, 4, p.light)
    b(-7, -13, 15, 2, p.light)
    b(-2, -20, 5, 6, p.light)
    for (let j of [-9, 2]) {
      b(j, -19, 8, 4, p.low)
      b(j + 1, -20, 6, 6, p.low)
      b(j + 1, -19, 6, 4, '#474051')
    }
    for (let i = 0; i < 3; i++) {
      b(-8 + i, -23 - i, 2, 2, k)
      b(7 - i, -23 - i, 2, 2, k)
    }
    b(-5, -26, 11, 2, k)
    b(-4, -26, 9, 1, p.trim)
    for (let j of [-12, 10]) {
      b(j, -20, 3, 7, k)
      b(j, -19, 3, 5, p.cloth)
      b(j + 1, -19, 1, 3, p.trim)
    }
    b(5, -12, 6, 1, k)
    b(4, -13, 3, 2, p.cloth)
  } else {
    if (variant === 5) {
      b(-1, -26, 2, 5, k)
      b(0, -27, 6, 3, k)
      b(1, -27, 4, 2, p.top)
      b(-5, -26, 5, 3, k)
      b(-4, -26, 3, 2, p.mid)
    } else {
      b(-4, -26, 4, 5, k)
      b(-3, -25, 2, 4, p.top)
      b(0, -25, 5, 4, k)
      b(1, -24, 3, 4, p.top)
    }
    b(-6, -23, 13, 13, k)
    b(-9, -21, 19, 10, k)
    b(-11, -18, 23, 5, k)
    b(-8, -21, 17, 9, p.mid)
    b(-10, -18, 21, 5, p.mid)
    b(-5, -22, 11, 3, p.top)
    b(-7, -14, 15, 3, p.light)
    b(-11, -20, 23, 2, p.low)
    for (const j of [-9, 1]) {
      b(j, -20, 9, 6, k)
      b(j + 1, -21, 7, 8, k)
      b(j + 1, -19, 7, 4, p.light)
      b(j + 2, -20, 5, 6, p.light)
      b(j + 2, -20, 3, 1, '#fff')
    }
    b(-1, -18, 3, 1, k)
  }
  for (const eye of [-5, 5]) {
    const ex = eye,
      ey = kind === 2 ? -18 : -18
    if (joy) {
      b(ex - 1, ey, 3, 1, p.eye)
      b(ex - 2, ey + 1, 1, 1, p.eye)
      b(ex + 2, ey + 1, 1, 1, p.eye)
    } else if (blink) b(ex - 1, ey + 1, 3, 1, p.eye)
    else {
      b(ex - 1, ey, 3, 3, p.eye)
      b(ex - 1, ey, 1, 1, '#fff5d4')
    }
    b(ex + (eye < 0 ? -3 : 1), -14, 3, 1, p.cheek)
  }
  if (variant === 5) {
    b(-3, -15, 7, 1, k)
    b(-2, -14, 5, 1, p.low)
  } else if (kind === 2) {
    b(-2, -15, 5, 2, '#b94a25')
    b(-1, -14, 3, 2, p.low)
  } else {
    b(-1, -15, 3, 2, k)
    b(0, -13, 1, 1, k)
    b(-2, -12, 2, 1, k)
    b(1, -12, 2, 1, k)
  }
  for (let side of [-1, 1]) {
    const ax = side === -1 ? -10 : 7,
      ay = joy
        ? -13 - (step % 2)
        : work
          ? -7 - (side > 0 ? foot : 1 - foot)
          : move
            ? -10 + (side > 0 ? 2 * foot : 2 - 2 * foot)
            : -9
    b(ax, ay, 4, 6, k)
    b(ax + 1, ay + 1, 2, 4, p.mid)
    b(ax + 1, ay + 3, 2, 2, p.light)
  }
  if (holding) mail(g, 4, -6, p.cloth)
  g.restore()
}
export function face(canvas, id, t) {
  const g = canvas.getContext('2d')
  g.clearRect(0, 0, 32, 32)
  if (id.length === 256) {
    pixelGrid(g, id, 0, 0, 32)
    return
  }
  pet(g, 16, 29, id, t, { head: false })
}
function plant(g, x, y, n = 1, col = '#43526a', leaf = '#709984') {
  rect(g, x - 1, y - 5 * n, 2, 5 * n, col)
  for (let j = 0; j < 4; j++) {
    const w = (3 + j) * n,
      z = y - (8 - j * 1.6) * n
    rect(g, x - w, z, 2 * w, 3 * n, col)
    rect(g, x - w + 1, z, Math.max(1, w - 1), n, leaf)
  }
  rect(g, x - 1, y - 10 * n, 2, n * 3, leaf)
}
function cloud(g, x, y, w, c, shade) {
  const cap = Math.max(2, ix(w / 13))
  rect(g, x, y, w, cap, c)
  rect(g, x + w * 0.12, y - cap, w * 0.65, cap + 1, c)
  rect(g, x + w * 0.25, y - cap * 2, w * 0.29, cap + 1, c)
  rect(g, x + w * 0.55, y - cap * 1.5, w * 0.14, cap, c)
  rect(g, x - w * 0.1, y + cap, w * 0.92, 1, shade)
  rect(g, x + w * 0.93, y + cap, w * 0.22, 1, shade)
}
function firework(g, x, y, t, offset, col, s) {
  const v = ((t + offset) % 1700) / 1700
  if (v > 0.83) return
  const r = v * 22 * s
  for (let i = 0; i < 12; i++) {
    const a = (i * Math.PI) / 6 + 0.06
    const xx = x + Math.cos(a) * r,
      yy = y + Math.sin(a) * r + v * v * s * 8
    if (v < 0.61) line(g, xx, yy, xx - Math.cos(a) * r * 0.21, yy - Math.sin(a) * r * 0.21, col, s)
    else if (i % 2 === 0) spark(g, xx, yy, col, s)
  }
}
function cottage(g, x, base, w, ht, seed, owner, light, t, celebrate) {
  const e = rng(14059 + seed * 456),
    hd = ix(ht / 3.1),
    W = w - 2,
    Y = base - ht,
    roofY = Y + hd
  const pal = [
    ['#b16a69', '#844b5a', '#f1ae7d', '#e1876c'],
    ['#7e6584', '#504b68', '#d59080', '#b47980'],
    ['#896685', '#513d5e', '#f3c189', '#c47f75'],
    ['#725b81', '#4b435f', '#bd8590', '#a87581'],
    ['#a36273', '#633f5a', '#de9585', '#c17578'],
  ]
  const accents = [
    ['#e5653f', '#813840', '#ffd692', '#efa366'],
    ['#397f79', '#294457', '#ffe5a6', '#98bb89'],
    ['#ec9941', '#81435b', '#fff0b1', '#f6bc68'],
  ]
  const [roof, shadow, wall, shade] = owner < 0 ? pal[seed % pal.length] : accents[owner]
  const ink = '#422f50',
    s = ix(w / 26) || 1
  const b = (X, y, width, h, c) => rect(g, x + X, y, width, h, c)
  const glass =
    celebrate && owner >= 0
      ? '#fff9a6'
      : light
        ? '#ffef96'
        : owner >= 0
          ? '#d79378'
          : e() < 0.28
            ? '#ffb475'
            : '#805971'
  const pane = (X, y, pw, ph) => {
    b(X - 1, y - 1, pw + 2, ph + 2, ink)
    b(X, y, pw, ph, glass)
    b(X, y, pw, 1, shade)
    if (pw >= 5) {
      b(X + ix(pw / 2), y, 1, ph, shadow)
      b(X, y + ix(ph * 0.44), pw, 1, shadow)
    }
    b(X - 1, y + ph, pw + 3, 1, shadow)
    if (light || celebrate) b(X + 1, y + 1, 1, Math.max(1, ph - 3), '#fffde1')
  }
  b(1, roofY, W - 1, base - roofY, ink)
  b(2, roofY + 1, W - 3, base - roofY - 2, wall)
  b(W * 0.78, roofY + 1, W * 0.2, base - roofY - 1, shade)
  b(3, roofY + 3, 1, base - roofY - 5, '#ffe3a4')
  const type = owner < 0 ? seed % 4 : [0, 1, 2][owner]
  if (type < 3) {
    const chim = ix(W * 0.7)
    b(chim, Y + 1, 4 * s, hd, ink)
    b(chim + 1, Y + 2, 3 * s - 1, hd - 1, shade)
    b(chim - 1, Y, 4 * s + 2, 2, shadow)
    if (ht > 27 && seed % 2) {
      for (let j = 0; j < 4; j++) {
        let f = (t / 850 + 2 * j) % 8
        b(chim + 1 + Math.sin(f) * 1.6, Y - 1 - 1.3 * f, 1 + f / 3, 1 + (f % 2), '#fff4cd93')
      }
    }
    for (let j = 0; j <= hd; j++) {
      const l = type === 1 ? 1 : ix(((hd - j) / hd) * (W * (type === 0 ? 0.42 : 0.23)))
      b(l, Y + j, W - 2 * l + 1, 1, ink)
      if (j > 0) b(l + 1, Y + j, W - 2 * l - 1, 1, j % (s + 2) === 0 ? shadow : roof)
      if (j < hd - 2 && type !== 1) b(l + 1, Y + j, Math.min(3, W - 2 * l - 1), 1, '#ffb478')
    }
    b(0, roofY, W + 1, 2, ink)
    b(0, roofY - 1, W + 1, 1, shadow)
    if (w > 30 && ht > 31) {
      const a = ix(W * 0.3)
      b(a, Y + hd * 0.45, 7 * s, hd * 0.6, ink)
      b(a + 1, Y + hd * 0.45, 7 * s - 2, hd * 0.55, wall)
      pane(a + 2, Y + hd * 0.56, Math.max(2, 7 * s - 4), ix(hd * 0.35))
      b(a - 1, Y + hd * 0.4, 7 * s + 2, 1, shadow)
    }
  } else {
    b(5, Y + 1, ix(W * 0.57), hd, shadow)
    b(6, Y + 2, ix(W * 0.5), hd, shade)
    b(2, Y + hd * 0.46, W - 3, hd * 0.6, ink)
    b(3, Y + hd * 0.46 + 1, W - 5, hd * 0.6 - 1, roof)
    b(1, roofY - 1, W, 2, ink)
    b(1, roofY - 2, W, 1, wall)
    b(W * 0.7, Y - 3, 1, hd + 3, shadow)
    b(W * 0.7 - 3, Y - 1, 7, 1, shadow)
    b(W * 0.7 - 2, Y - 3, 5, 1, shadow)
  }
  b(2, roofY + 2, W - 3, 2, shade)
  const avail = base - roofY - 7,
    n = avail > 17 && w > 30 ? 3 : 2,
    gap = ix(W / (n + 0.55))
  const tall = avail > 20,
    ph = Math.max(3, ix(tall ? avail * 0.36 : avail * 0.66)),
    pw = Math.max(3, ix(gap * 0.54))
  for (let j = 0; j < n; j++) pane(4 + j * gap, roofY + 5, pw, ph)
  if (tall) {
    const fy = roofY + ph + 8,
      h = base - fy
    b(2, fy - 2, W - 2, 2, shadow)
    b(3, fy + 1, gap * 1.7, h - 2, ink)
    b(4, fy + 2, gap * 1.7 - 2, h - 3, glass)
    b(4 + gap * 0.7, fy + 2, 1, h - 2, shadow)
    b(W * 0.65, fy + 1, gap * 0.83, h, ink)
    b(W * 0.65 + 1, fy + 2, gap * 0.83 - 2, h - 1, shadow)
    b(W * 0.65 + 2, fy + 3, gap * 0.83 - 4, h * 0.34, glass)
    const stripe = Math.max(2, ix(W / 9))
    for (let j = 0; j < 8; j++) b(2 + j * stripe, fy - 1, stripe, j % 2 ? 3 : 4, j % 2 ? '#ffebb5' : roof)
  }
  b(0, base - 2, W + 2, 2, ink)
}
export function town(canvas, m, t, cover = false) {
  const g = canvas.getContext('2d'),
    tiny = !cover && canvas.width < 500,
    W = canvas.width,
    H = canvas.height
  const qa = m.dusk === true,
    party = m.party
  const rand = rng(2361),
    base = H - (cover ? 38 : 2)
  const colors = qa
    ? ['#caa2c3', '#ecac9e', '#ffd48d', '#ff9581']
    : ['#f4aa88', '#ffc78b', '#ffdf9f', '#ffa57c']
  if (party) {
    colors[0] = '#d59cd0'
    colors[1] = '#ffbe9e'
    colors[2] = '#ffd18c'
  }
  gradient(g, W, H, [
    [0, colors[0]],
    [0.3, colors[1]],
    [0.69, colors[2]],
    [1, colors[3]],
  ])
  const sx = tiny ? W * 0.84 : cover ? W * 0.78 : W * 0.642,
    sy = tiny ? H * 0.42 : cover ? H * 0.545 : H * 0.386,
    rad = cover ? 30 : tiny ? 11 : 16
  disc(g, sx, sy, rad + 6, '#fffacc22')
  disc(g, sx, sy, rad + 3, '#fffacc55')
  disc(g, sx, sy, rad, '#fff3ba')
  for (let i = 0; i < 10; i++) {
    const y = sy - 1 + rand() * rad * 1.55
    rect(g, sx - rad - 7 + rand() * 12, y, rad * 2 + rand() * 22, 1, '#ffcc8890')
  }
  for (let i = 0; i < (tiny ? 4 : 13); i++) {
    const x = ((rand() * W + (t / 2300) * (0.7 + rand()) + W + 18) % (W + 55)) - 28,
      y = rand() * H * 0.4 + H * (cover ? 0.21 : 0.1)
    const allowed = tiny ? x >= W * 0.74 || y > H * 0.44 : x > W * 0.4
    if (allowed) cloud(g, x, y, 14 + ix(rand() * (cover ? 58 : 30)), '#ffedbdc0', '#fff2dbab')
  }
  for (let j = 0; j < 35; j++) {
    const x = rand() * W,
      y = rand() * H * 0.78
    if (x > W * 0.41 || y > H * 0.68)
      rect(g, x, y, rand() * 42 + 3, 1, rand() > 0.45 ? '#fff4cd4d' : '#d4777640')
  }
  for (let j = 0; j < 2; j++) {
    let x = 0
    while (x < W) {
      const w = ix(rand() * (cover ? 23 : 10)) + 5,
        amp = cover ? 0.18 + 0.12 * j : tiny ? 0.22 : x < W * 0.39 ? 0.22 : 0.52,
        h = ix((0.4 + 0.54 * rand() + 0.1 * (1 - j)) * H * amp),
        y = base - h
      const col = j === 0 ? '#dd8b7c' : '#a16b82'
      rect(g, x, y, w, h, col)
      rect(g, x, y, 2, h, j === 0 ? '#f5a075' : '#c67c78')
      if (rand() > 0.6) {
        rect(g, x + 2, y - 3, 3, 3, col)
        rect(g, x + 3, y - 6, 1, 4, col)
      }
      if (w > 8) for (let k = 0; k < 4; k++) rect(g, x + 4, k * 4 + y + 3, 2, 2, '#ffcb85')
      x += w - 1
    }
  }
  for (let i = 0; i < 5; i++) {
    const x = W * (tiny ? 0.67 : 0.71) + i * 6 + Math.sin(t / 5000 + i) * 6,
      y = H * (cover ? 0.39 : 0.12) + (i % 3) * 3
    if (!tiny || i > 2) {
      const v = ((Math.floor(t / 330) + i) % 3) - 1
      line(g, x - 2, y - 1 + v, x, y, '#724759')
      line(g, x, y, x + 2, y - 1 + v, '#724759')
    }
  }
  const bw = W / 15,
    own = tiny ? [2, 7, 12] : [7, 10, 13],
    peaks = []
  if (!tiny)
    for (let i = 0; i < 15; i++) {
      const x = i * bw + 2,
        ht = ix(H * (cover ? 0.095 : i < 6 ? 0.08 : 0.19))
      plant(g, x, base, Math.max(1, ix(ht / 7)), '#765077', '#95617a')
    }
  for (let i = 0; i < 15; i++) {
    const owner = own.indexOf(i),
      x = i * bw
    const ht = cover
      ? ix(H * (owner >= 0 ? 0.257 : 0.155 + rand() * 0.065))
      : tiny
        ? ix(H * (owner >= 0 ? 0.275 : 0.15 + rand() * 0.085))
        : i < 6
          ? ix(H * (0.115 + rand() * 0.057))
          : owner >= 0
            ? [43, 52, 45][owner]
            : ix(25 + rand() * 12)
    if (owner >= 0) peaks[owner] = [ix(x + bw / 2), base - ht]
    cottage(
      g,
      ix(x),
      base,
      ix(bw),
      ht,
      13 + i,
      owner,
      m.lights?.[owner] ?? (owner === 0 || owner === m.peer || party),
      t,
      party && owner >= 0,
    )
    if (i % 3 !== 0) plant(g, x, base - 1, i < 6 || tiny ? 1 : 2, '#473554', '#685573')
  }
  rect(g, 0, base - 1, W, H - base + 1, '#3e2d47')
  rect(g, 0, base, W, 1, '#72485a')
  if (!cover && m.flight) {
    const right = m.flight === 1,
      a = peaks[right ? 0 : m.peer],
      b = peaks[right ? m.peer : 0],
      v = m.phase
    const route = (r) => [
      a[0] + (b[0] - a[0]) * r,
      a[1] * (1 - r) + b[1] * r - (tiny ? 22 : 27) - (tiny ? 5 : 18) * Math.sin(r * Math.PI),
    ]
    const length = Math.abs(b[0] - a[0])
    for (let i = 0; i < length; i += 5) {
      const [x, y] = route(i / length)
      rect(g, x, y, 3, 1, '#713c4e')
    }
    const [x, y] = route(v)
    mail(g, x, y, right ? '#b83728' : '#227450')
    spark(g, x + 10, y - 3, '#fff7bc', 1 + (ix(t / 120) % 2))
  }
  if (party) {
    for (const p of peaks)
      for (let k = 0; k < 4; k++)
        spark(g, p[0] + Math.sin(k * 8 + t / 1500) * 11, p[1] - 4 - k * 4, '#fff49f', 1)
    for (let i = 0; i < 4; i++)
      firework(
        g,
        ix(W * (cover ? [0.13, 0.34, 0.57, 0.88][i] : i * 0.137 + 0.48)),
        ix(H * (cover ? 0.51 : 0.21)),
        t,
        i * 379,
        ['#fffcdb', '#fcff95', '#fff5d5', '#ffb868'][i],
        cover ? 2 : 1,
      )
  }
  if (cover) {
    rect(g, 0, base + 3, W, H - base - 4, '#36283e')
    for (let i = 0; i < 3; i++) {
      const x = ix(W / 2 + (i - 1) * 81)
      rect(g, x - 28, base - 1, 57, 3, '#312039')
      pet(g, x, base - 3, i, t + i * 270, { scale: 2, joy: party, holding: i === 0 && !party })
    }
  }
  return peaks
}

export function room(canvas, avatar, t, mode = 'idle', guest = null, v = 1, party = false) {
  const id = Math.max(0, presets.indexOf(avatar)) % 3
  const g = canvas.getContext('2d'),
    w = 80,
    h = 75,
    ink = '#35253c',
    wood = '#905242',
    shadow = '#603947',
    light = '#efa465'
  const pal = [
    ['#704050', '#4b2c41', '#cf7354', '#ffb775'],
    ['#385058', '#2e3346', '#56938d', '#9bdbc1'],
    ['#6b4543', '#412f42', '#ca8c47', '#f6ce74'],
  ][id]
  const r = (x, y, a, b, c) => rect(g, x, y, a, b, c),
    stage = ix(t / 170),
    busy = mode === 'work' || mode === 'tests'
  r(0, 0, w, h, pal[0])
  for (let x = 3; x < 81; x += 8) {
    r(x, 0, 1, h, pal[1])
    r(x + 1, 0, 1, h, '#ffbd7e21')
  }
  r(0, 0, 80, 3, ink)
  r(0, 3, 80, 2, shadow)
  const wx = id === 1 ? 23 : 27,
    wy = 7
  r(wx - 3, wy - 2, 48, 34, ink)
  r(wx - 1, wy, 44, 30, pal[2])
  r(wx, wy + 1, 42, 28, id === 0 ? '#ee8c6a' : id === 1 ? '#8980af' : '#6985bb')
  r(wx, wy + 8, 42, 19, id === 0 ? '#ffb472' : id === 1 ? '#e49695' : '#ba90b0')
  r(wx, wy + 14, 42, 13, '#f3b086')
  disc(g, wx + 32, wy + 10, 4, '#fff2ba')
  r(wx + 25, wy + 12, 13, 1, '#fcd898')
  for (let j = 0; j < 5; j++) {
    const x = wx + 2 + ((ix(t / 1500) + j * 9) % 29),
      y = wy + 2 + j * 2
    r(x, y, 6, 1, '#ffe6b9')
  }
  for (let j = 0; j < 7; j++) {
    const x = wx + 6 * j,
      y = wy + 19 - ((j * 23 + id * 3) % 6)
    r(x, y, 6, wy + 29 - y, j % 2 ? '#846084' : '#684f75')
    r(x + 1, y + 2, 1, 2, '#ffc981')
    r(x + 4, y + 2, 1, 2, '#f4af70')
    r(x + 1, y + 6, 1, 2, '#eb9e76')
  }
  r(wx, wy + 12, 42, 1, ink)
  r(wx + 19, wy + 1, 2, 28, ink)
  r(wx - 4, wy + 28, 50, 3, ink)
  r(wx - 4, wy + 28, 50, 1, wood)
  for (let side of [0, 1]) {
    const x = side ? wx + 38 : wx - 2
    r(x, wy, 6, 8, pal[1])
    r(x + 1, wy, 4, 12, pal[2])
    r(x + 2, wy, 2, 16, pal[0])
    r(x + 1, wy, 1, 9, pal[3])
  }
  const shelf = id === 1 ? 63 : 0
  for (let j = 0; j < 2; j++) {
    const y = 18 + 14 * j
    r(shelf, y, 17, 3, ink)
    r(shelf, y, 16, 1, wood)
    for (let k = 0; k < 5; k++) {
      const ht = 5 + ((j * 3 + k * 7) % 5)
      r(shelf + k * 3, y - ht, 2, ht, [pal[2], '#e28b63', '#ffce8a', '#9abcd0', pal[1]][(j + k + id) % 5])
      r(shelf + k * 3, y - 2, 2, 1, '#f3bf7a')
    }
  }
  const lx = id === 1 ? 12 : 19
  r(lx - 1, 0, 2, 11, ink)
  r(lx - 3, 10, 6, 3, ink)
  r(lx - 5, 12, 10, 2, pal[2])
  r(lx - 6, 14, 12, 2, ink)
  r(lx - 4, 16, 8, 1, '#ffc75b')
  r(lx - 2, 17, 4, 2, '#ffe799')
  for (let k = 0; k < 16; k++) r(lx - k * 0.65 - 3, 17 + k, 6 + 1.35 * k, 1, '#fff18318')
  r(0, 44, 80, 12, pal[1])
  r(0, 56, 80, 19, ink)
  for (let j = 0; j < 3; j++) {
    r(0, 57 + j * 6, 80, 5, '#65404a')
    r(0, 57 + j * 6, 80, 1, '#9c5950')
    for (let k = 0; k < 3; k++) r(k * 33 + (j % 2 ? 16 : 0), 57 + j * 6, 1, 5, ink)
  }
  r(5, 63, 69, 9, pal[1])
  r(8, 64, 63, 6, pal[0])
  r(9, 66, 60, 1, pal[2])
  const pot = id === 1 ? 7 : 72
  r(pot - 5, 46, 10, 10, ink)
  r(pot - 4, 47, 8, 7, '#c2694d')
  r(pot - 6, 45, 12, 3, light)
  r(pot - 5, 45, 10, 1, '#f6ac70')
  r(pot, 32, 1, 13, '#486652')
  for (let j = 0; j < 3; j++) {
    const dx = j % 2 ? -1 : 1
    r(pot + (dx < 0 ? -5 : 0), 35 + j * 3, 6, 3, '#5ba676')
    r(pot + (dx < 0 ? -6 : 2), 34 + j * 3, 5, 2, '#9aca72')
  }
  const pairing = guest !== null,
    walk = mode === 'coming' || mode === 'leaving',
    partyPose = party || mode === 'cheer'
  const center = pairing ? 54 : 40
  r(center - 9, 28, 19, 22, ink)
  r(center - 8, 29, 17, 19, pal[1])
  r(center - 7, 29, 15, 1, pal[2])
  if (!partyPose) {
    r(8, 53, 64, 5, ink)
    r(8, 53, 64, 2, '#d58349')
    r(9, 53, 62, 1, '#ffbd72')
    for (let x of [10, 66]) {
      r(x, 58, 4, 10, ink)
      r(x, 58, 2, 9, wood)
    }
  }
  if (pairing) {
    const X = mode === 'coming' ? -14 + 35 * v : mode === 'leaving' ? 21 - 36 * v : 21
    pet(g, X, partyPose ? 60 : 53, guest, t + 467, { joy: partyPose, move: walk, holding: !partyPose })
  }
  pet(g, center, partyPose ? 60 : 52, avatar, t, {
    joy: partyPose,
    work: busy || mode === 'idle',
    holding: mode === 'letter',
  })
  if (!partyPose) {
    const dx = pairing ? center - 1 : center
    r(dx - 11, 43, 23, 10, ink)
    r(dx - 10, 44, 21, 8, '#514859')
    r(dx - 9, 44, 19, 1, '#a9918b')
    r(dx - 13, 52, 27, 2, '#b99988')
    r(dx - 12, 53, 25, 1, '#645366')
    if (busy) {
      r(dx - 9, 46, 19, 6, '#28263a')
      for (let j = 0; j < 3; j++) {
        r(dx - 7, 46 + j * 2, 2, 1, pal[3])
        r(dx - 4, 46 + j * 2, 3 + ((stage + j * 3) % 9), 1, j === 0 ? '#f8cf95' : '#83debd')
      }
    } else {
      r(dx - 2, 47, 5, 3, pal[3])
      r(dx - 1, 46, 3, 5, pal[3])
      r(dx, 48, 1, 1, pal[1])
    }
    if (!pairing) {
      r(14, 46, 9, 6, ink)
      r(13, 45, 7, 8, '#f5cb98')
      r(20, 47, 2, 3, wood)
      r(14, 46, 5, 1, wood)
      r(13, 51, 7, 1, '#e78750')
      for (let i = 0; i < 3; i++) {
        let p = (i * 3 + Math.floor(t / 400)) % 9
        r(15 + Math.sin(p), 44 - p, 2, 1, '#fff2c563')
      }
      r(57, 50, 10, 3, ink)
      r(57, 50, 10, 1, pal[2])
      r(58, 48, 8, 2, '#fde4a6')
    }
  }
  if (mode === 'ask' || mode === 'await') {
    const sx = pairing ? 27 : 55,
      sy = stage % 6 < 3 ? 14 : 15
    r(sx - 1, sy - 1, 12, 13, ink)
    r(sx - 2, sy, 14, 11, ink)
    r(sx - 1, sy, 12, 11, '#ffde92')
    r(sx, sy - 1, 10, 12, '#ffde92')
    r(sx + 1, sy + 11, 3, 2, '#ffde92')
    const pattern =
      mode === 'ask'
        ? ['01110', '10001', '00001', '00010', '00100', '00000', '00100']
        : ['00100', '00100', '00100', '00100', '00100', '00000', '00100']
    pattern.forEach((s, j) =>
      [...s].forEach((v, i) => {
        if (v === '1') r(sx + i + 2, sy + 2 + j, 1, 1, ink)
      }),
    )
  }
  if (phaseWork(mode)) {
    for (let j = 0; j < 3; j++) r(center - 5 + 4 * j, 20, 2, 2, j === stage % 3 ? '#fff1ae' : pal[2])
  }
  if (mode === 'letter') {
    mail(g, pairing ? 17 : 56, 22 + (stage % 2), pal[2])
    spark(g, pairing ? 9 : 65, 16, '#fff3bd')
  }
  if (partyPose) {
    for (let j = 0; j < 18; j++) {
      const x = (j * 41 + 2 * stage) % 78,
        y = 4 + ((j * 17 + 2 * stage) % 51)
      if (Math.abs(x - center) > 11 || y < 29) spark(g, x, y, ['#fff294', '#8ef4d3', '#ffb59c'][j % 3], 1)
    }
  }
}
export { rect, line, disc, spark, rng, gradient, mail, cloud }
function phaseWork(mode) {
  return mode === 'work' || mode === 'tests'
}
