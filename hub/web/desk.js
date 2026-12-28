// A faithful size constraint, not a renderer for the current device firmware.
import { room } from './art.js'

const modes = {
  send: ['待发送', '#ffb277', 'letter'],
  accept: ['待接单', '#ffdb79', 'await'],
  reply: ['待回复', '#d6bbff', 'work'],
  review: ['收到答复', '#8de1b4', 'cheer'],
}
const mini = document.createElement('canvas')
mini.width = 80
mini.height = 75

export function renderDesk(canvas, frame, t) {
  if (!canvas || !frame) return
  const g = canvas.getContext('2d')
  g.imageSmoothingEnabled = false
  const text = (value, x, y, size, color = '#fffaea', limit = 440, align = 'left') => {
    g.font = 'bold ' + size + 'px "Microsoft YaHei","PingFang SC",sans-serif'
    g.fillStyle = color
    g.textAlign = align
    g.textBaseline = 'middle'
    const chars = [...value]
    let visible = value
    while (chars.length && g.measureText(visible).width > limit) {
      chars.pop()
      visible = chars.join('') + '…'
    }
    g.fillText(visible, Math.round(x), y)
  }
  const box = (x, y, w, h, col) => {
    g.fillStyle = col
    g.fillRect(x, y, w, h)
  }
  const paint = (avatar, x, y, w, h, mode = 'work') => {
    room(mini, avatar, t, mode)
    g.drawImage(mini, x, y, w, h)
  }
  const { pending, slots, owner } = frame.team
  box(0, 0, 480, 272, '#221e20')
  box(0, 41, 480, 1, '#57474b')
  box(14, 16, 10, 10, '#ffad70')
  text('小镇信箱', 33, 21, 18)
  text(owner.agent, 246, 21, 15, '#dbcec1', 150, 'center')
  text(pending + ' 待处理', 465, 21, 15, '#ffd095', 110, 'right')
  if (!pending) {
    paint(owner.avatar, 32, 68, 160, 150)
    text('暂时没有待办', 217, 121, 22)
    text('有新信时，伙伴会来串门。', 217, 159, 15, '#d8c5bc')
  } else {
    const size = slots.length === 1 ? 164 : 128
    slots.forEach((slot, i) => {
      const [label, color, mode] = modes[slot.kind]
      const x = Math.round(240 + (i - (slots.length - 1) / 2) * 156)
      if (slots.length === 1) {
        paint(slot.avatar, 36, 64, 168, 157, mode)
        text(label, 232, slot.agent ? 97 : 114, 20, color)
        text(slot.agent || slot.peer, 232, slot.agent ? 134 : 153, 24, '#fff4eb', 210)
        if (slot.agent) text('协作人 · ' + slot.peer, 232, 173, 16, '#d8c5bc', 210)
      } else {
        paint(slot.avatar, x - size / 2, 54, size, 120, mode)
        text(slot.agent || slot.peer, x, 193, 17, '#fff4eb', 136, 'center')
        text(slot.agent ? label + ' · ' + slot.peer : label, x, 218, 15, color, 136, 'center')
      }
    })
  }
  box(0, 235, 480, 1, '#57474b')
  text('在电脑上查看全文和确认', 15, 254, 14, '#d2beb6')
  text(pending > 3 ? '另有 ' + (pending - 3) + ' 封' : 'Agent Desk', 465, 254, 14, '#f7ad7d', 130, 'right')
}
