// Pure JS. The browser and the plugin compile the same offline rule set.
// Only a field label and a category leave this function on a match.
const normalize = (text) => text.normalize('NFKC').replace(/[\u00ad\u200b-\u200f\u2060\ufeff]/gu, '')
export const fold = (text) => normalize(text).toLowerCase().replaceAll('\\', '/').replace(/\s+/gu, '')

const labels = {
  topic: '标题', question: '问题', answer: '答复', source: '来源', prompt: '委派输入',
  name: '角色名', mission: '职责', project: '项目别名', skills: '专长',
}

export function scanner(patterns) {
  if (!Array.isArray(patterns) || !patterns.length || patterns.some((rule) =>
    !Array.isArray(rule) || rule.length !== 2 || rule.some((item) => typeof item !== 'string' || !item.trim())))
    throw new Error('外发检查规则无效')
  const rules = patterns.map(([category, source]) => [category, new RegExp(source, 'iu')])
  return (body, privateValues = []) => {
    const matching = (text) => {
      const normalized = normalize(text)
      const hit = rules.find(([, pattern]) => pattern.test(normalized))
      if (hit) return hit[0]
      const value = fold(normalized)
      return privateValues.find(([, secret]) => secret && value.includes(secret))?.[0]
    }
    for (const [field, label] of Object.entries(labels)) {
      if (body[field] === undefined) continue
      for (const text of [body[field]].flat()) {
        if (typeof text !== 'string') return '外发字段格式无效。'
        const category = matching(text)
        if (category) return '已拦截' + label + '中的' + category + '，请删除或脱敏后重试。'
      }
    }
    for (const [left, right] of [['topic', 'question'], ['answer', 'source']]) {
      if (!body[left] || !body[right]) continue
      const category = matching(body[left] + body[right])
      if (category)
        return '已拦截' + labels[left] + '和' + labels[right] + '中的' + category + '，请删除或脱敏后重试。'
    }
  }
}
