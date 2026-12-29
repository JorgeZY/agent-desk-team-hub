import { fields, lookKey, lookFormat, palette, symbols } from './avatar.mjs'

// Keep labels separate from stored names. The same options are used by the
// pickers and the copyable prompt, including in a browser without Claude Code.
export const labels = {
  hair: [
    '发型或动物',
    '齐耳短发',
    '利落短发',
    '长卷发',
    '双麻花辫',
    '丸子头',
    '小卷发',
    '猫咪',
    '狐狸',
    '兔子',
  ],
  color: [
    '发色 / 毛色',
    '栗棕',
    '墨黑',
    '橘色',
    '金黄',
    '银白',
    '薄荷',
    '湖蓝',
    '紫罗兰',
    '樱粉',
    '赤红',
    '青绿',
    '奶油',
  ],
  skin: ['肤色', '桃杏', '暖杏', '蜜糖', '琥珀', '深棕'],
  coat: [
    '衣服颜色',
    '青绿',
    '海蓝',
    '朱红',
    '玫瑰',
    '紫罗兰',
    '草绿',
    '琥珀',
    '奶油',
    '深蓝',
    '薄荷',
    '梅紫',
    '天蓝',
  ],
  scarf: [
    '围巾颜色',
    '琥珀',
    '朱红',
    '海蓝',
    '青绿',
    '玫瑰',
    '奶油',
    '草绿',
    '紫罗兰',
    '深蓝',
    '薄荷',
    '梅紫',
    '天蓝',
  ],
  hat: ['头饰', '无', '贝雷帽', '鸭舌帽', '巫师帽', '耳机', '花朵', '嫩芽', '星链', '蝴蝶结', '护目镜'],
  glasses: ['眼镜', '无', '圆框', '方框'],
  item: ['手持物', '无', '相机', '信封', '星星', '书本', '咖啡', '鲜花', '提灯', '画笔'],
  outfit: ['服装', '外套', '裙装', '披风', '背带裤'],
}
const collection = [
  [
    '观星师',
    {
      hair: 'waves',
      color: 'violet',
      coat: 'navy',
      scarf: 'amber',
      hat: 'stars',
      glasses: 'round',
      item: 'star',
      outfit: 'cape',
    },
  ],
  [
    '海风邮差',
    { hair: 'short', color: 'black', skin: 'tan', coat: 'blue', scarf: 'red', hat: 'cap', item: 'letter' },
  ],
  [
    '花艺师',
    {
      hair: 'braids',
      color: 'brown',
      coat: 'rose',
      scarf: 'cream',
      hat: 'flower',
      item: 'flower',
      outfit: 'dress',
    },
  ],
  ['摄影猫', { hair: 'cat', color: 'ginger', coat: 'teal', scarf: 'blue', item: 'camera' }],
  ['巡林员', { hair: 'bob', color: 'ginger', coat: 'leaf', scarf: 'red', item: 'lantern', hat: 'beret' }],
  [
    '音乐人',
    {
      hair: 'curls',
      color: 'black',
      skin: 'umber',
      coat: 'blue',
      scarf: 'amber',
      hat: 'phones',
      item: 'coffee',
    },
  ],
  ['图书员', { hair: 'bun', color: 'black', coat: 'teal', scarf: 'amber', glasses: 'round', item: 'book' }],
  ['守夜狐', { hair: 'fox', color: 'ginger', coat: 'teal', scarf: 'red', item: 'lantern', hat: 'leaf' }],
  [
    '画家兔',
    { hair: 'bunny', color: 'cream', coat: 'plum', scarf: 'rose', item: 'brush', outfit: 'overalls' },
  ],
  ['魔法师', { hair: 'bob', color: 'mint', coat: 'violet', hat: 'wizard', scarf: 'amber', item: 'star' }],
  [
    '咖啡师',
    {
      hair: 'waves',
      color: 'silver',
      skin: 'deep',
      coat: 'red',
      scarf: 'rose',
      hat: 'bow',
      outfit: 'dress',
      item: 'coffee',
    },
  ],
  [
    '飞行员',
    {
      hair: 'short',
      color: 'gold',
      coat: 'amber',
      scarf: 'sky',
      hat: 'goggles',
      item: 'letter',
      outfit: 'overalls',
    },
  ],
]
const pick = (a) => a[Math.floor(Math.random() * a.length)]
export function inspirations(round = 0) {
  const choices = collection.slice((round % 2) * 6, (round % 2) * 6 + 6)
  return choices.map(([name, style]) => {
    const d = { ...style }
    if (round >= 2) {
      d.color = pick(fields.color)
      d.coat = pick(fields.coat)
      d.scarf = pick(fields.scarf.filter((c) => c !== d.coat))
      if (!isAnimal(d)) d.skin = pick(fields.skin)
    }
    return { name, avatar: lookKey(d) }
  })
}
export function isAnimal(design) {
  return ['cat', 'fox', 'bunny'].includes(design.hair)
}

export function prompt(description, mode) {
  const task =
    '请根据描述创作一个原创的全身像素角色「' + description + '」。只返回一个 JSON 对象，不要附带 Markdown。'
  if (mode === 'design') {
    const options = Object.entries(fields)
      .map(
        ([k, v]) =>
          k + '（' + labels[k][0] + '）任选其一，' + v.map((s, i) => s + '=' + labels[k][i + 1]).join('、'),
      )
      .join('\n')
    return (
      task +
      '\n使用 TeamHub 的 64×64 动态角色画法。format 为 "' +
      lookFormat +
      '"，design 为造型对象，只使用下列英文键和值。突出一个能体现角色特点的头饰或手持物，衣服与围巾颜色形成对比。\n' +
      options +
      '\n参考结构 ' +
      JSON.stringify({ format: lookFormat, design: collection[0][1] })
    )
  }
  const n = Number(mode)
  return (
    task +
    '\n居中，透明背景，双脚靠近底边。轮廓清晰，发丝有高光与阴影，眼睛有反光，服装有层次，突出一件标志性配饰。\nformat 为 "agent-desk-' +
    n +
    '-v1"，pixels 为 ' +
    n +
    ' 个字符串组成的数组，从上到下，每行恰好 ' +
    n +
    ' 个字符。每个字符表示一个像素，0 为透明。返回前核对每一行长度。\n默认色表 ' +
    palette.map((c, i) => symbols[i + 1] + '=' + c).join('，') +
    '。\n也可额外提供 palette 数组替换默认色表，最多 63 个六位小写 RGB 色值，不带 #。依次用 ' +
    symbols.slice(1) +
    ' 表示这些颜色，不可使用未定义的索引。'
  )
}
