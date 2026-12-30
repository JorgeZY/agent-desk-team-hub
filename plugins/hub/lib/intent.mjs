// Only a host expansion of a user-only slash command reaches this parser.
// Return one exact capability and optionally the initial action it consumes.
import { check, editQuestion, hash, HubError } from './local.mjs'

const letter = /^[a-f0-9]{32}$/
const actions = new Map([
  ['接单', 'accept'], ['接受', 'accept'], ['确认处理', 'accept'], ['我来处理', 'accept'],
  ['婉拒', 'decline'], ['完成', 'done'], ['标记完成', 'done'], ['撤回', 'cancel'],
])
const action = (op, payload, extra = {}) => ({
  grant: { actions: [op], ...extra }, input: { op, ...payload },
})

export function intent(name, arg, ctx, config, revision) {
  if (name === 'control') {
    const start = /^start ([a-f0-9]{32})$/.exec(arg)
    check(start, '请指定需要开始的完整问题编号。')
    const key = start[1]
    return action('read', { letter_id: key }, { letter: key, draft: true, start: true })
  }
  if (name === 'find') return action('find', { query: arg }, { query: hash(arg) })
  if (name === 'agent') {
    if (!arg) return action('mine')
    const match = /^(修改|更新|暂停|恢复)\s+([a-f0-9]{32})(?:\s|$)/.exec(arg)
    if (match) {
      const paused = ['暂停', '恢复'].includes(match[1]) ? match[1] === '暂停' : undefined
      return { grant: { actions: ['mine', 'update'], target: match[2], paused } }
    }
    check(!/^(?:修改|更新|暂停|恢复)/.test(arg), '修改角色时请指定完整角色 ID。')
    return { grant: { actions: ['mine', 'create'] } }
  }
  if (name === 'avatar') return { grant: { actions: ['avatar'] } }
  if (name === 'reply') {
    const key = arg.replace(/^给\s+/, '').split(/\s/)[0]
    check(letter.test(key), '请用 /hub:reply 加完整问题编号。')
    return { grant: { actions: ['read', 'reply'], letter: key, draft: true } }
  }
  if (name === 'inbox' || name === 'delegate') {
    const [verb, key, more] = arg.split(/\s+/)
    if (actions.has(verb) && (name === 'inbox' || verb === '撤回')) {
      check(letter.test(key) && !more, '请在操作后指定一个完整信件 ID。')
      return { grant: { actions: ['status', actions.get(verb)], letter: key } }
    }
    if (['信封', '进度'].includes(verb) && letter.test(key) && !more)
      return action('status', { letter_id: key }, { letter: key })
    if (name === 'delegate') {
      if (verb === '改稿') {
        const edit = editQuestion(ctx, config, key, revision)
        return { grant: { actions: ['find', 'mine', 'delegate'], ...edit } }
      }
      const ids = arg.match(/\b[a-f0-9]{32}\b/g) ?? []
      check(ids.length <= 1, '请一次只选择一位收件人。')
      return { grant: { actions: arg ? ['find', 'mine', 'delegate'] : ['find'], target: ids[0] } }
    }
    if (letter.test(arg)) return action('read', { letter_id: arg }, { letter: arg })
    const view = arg === '进度' ? 'progress' : 'pending'
    return action('inbox', { view }, { view })
  }
  throw new HubError('请使用本人可操作的 TeamHub 命令。')
}
