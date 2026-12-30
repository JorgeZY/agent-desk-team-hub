// Shared, offline checks for text that could leave the sender's machine.
// Errors name the field and rule only. Do not echo a match, even locally.
import fs from 'node:fs'
import path from 'node:path'
import { base, check, hash, read } from './local.mjs'
import { fold, scanner } from './scan.mjs'

// Validate the complete, packaged rule set, including syntactically valid
// partial upgrades. JSON normalization permits different checkout line endings.
const ruleFile = new URL('./sensitive.json', import.meta.url)
const source = fs.readFileSync(ruleFile)
const rules = JSON.parse(source.toString('utf8'))
check(hash(JSON.stringify(rules)) === 'dd0f33ddf136cc1749df6975f33fc8cdee0d53fc736e162b14ea871102b5a90b',
  '已拦截请求。外发检查规则与插件版本不符。')
const scan = scanner(rules)

// Legacy mail and local role instructions may predate the outbound checks.
// Do not echo detected secrets to a model or repeat them in a diagnostic.
export function modelText(text) {
  if (text == null) return text
  return scan({ prompt: text }) ? '（敏感内容已在本机隐藏）' : text
}

// Check outbound input even before the first pairing has completed.
export function checkPrompt(text, ctx) {
  const values = ctx ? localValues(ctx).values : []
  if (!ctx) privateTerms(values)
  const warning = scan({ prompt: text }, values)
  check(!warning, warning)
}

// Only an explicit absolute rules file is shared across profiles. Never
// inherit the other profile's configuration, role notes or device key.
export function privateTerms(values = []) {
  const local = path.join(base, 'private-terms.txt')
  const shared = process.env.TEAM_HUB_SHARED_TERMS_FILE
  const invalid = '请核对本机禁发词文件的位置、权限、大小及 UTF-8 编码。'
  const versions = []
  for (const file of shared === undefined ? [local] : [local, shared]) {
    const required = file === shared
    check(path.isAbsolute(file) && path.basename(file) === 'private-terms.txt', invalid)
    try {
      const info = fs.lstatSync(file, { throwIfNoEntry: false })
      if (!info && !required) {
        versions.push(null)
        continue
      }
      check(info?.isFile() && info.size <= 262144, invalid)
      const bytes = fs.readFileSync(file)
      check(bytes.length === info.size, invalid)
      const words = new TextDecoder('utf-8', { fatal: true }).decode(bytes)
      check(words.length <= 65536, invalid)
      for (const line of words.split(/\r?\n/)) {
        const term = line.trim()
        if (term && !term.startsWith('#')) values.push(['本机敏感词', fold(term)])
      }
      versions.push([hash(file), hash(bytes)])
    } catch {
      check(false, invalid)
    }
  }
  return hash(JSON.stringify(versions))
}

function identityValues(ctx) {
  const values = [
    ['会话标识', ctx.session], ['会话标识', ctx.tag], ['会话标识', ctx.proof],
  ]
  if (ctx.project.length > 2) values.push(['本机路径', fold(ctx.project)])
  const terms = privateTerms(values)
  return { terms, values }
}

// A role may explicitly share its own notes with the model. That opt-in
// never overrides newer local/shared terms or permits a route credential.
export function modelReadAllowed(ctx, { letter, local_instructions }) {
  try {
    check(source.equals(fs.readFileSync(ruleFile)), '检查规则已变化。')
    const { values } = identityValues(ctx)
    const content = {}
    for (const field of ['topic', 'question', 'answer', 'source'])
      if (letter[field] != null) content[field] = letter[field]
    content.prompt = [letter.peer, letter.agent_name, letter.project, letter.mission,
      local_instructions].filter((v) => v != null)
    return !scan(content, values)
  } catch {
    return false
  }
}

function localValues(ctx, notes) {
  const { terms, values } = identityValues(ctx)
  const protect = (text) => {
    if (!text) return
    for (const part of new Set([text, ...text.split(/\r?\n/)])) {
      const note = fold(part)
      if (note.length >= 4) values.push(['本机私有说明', note])
    }
  }
  protect(notes)
  // Protect direct copies of private notes, including when asking without a courier.
  const folder = path.join(ctx.folder, 'roles')
  if (fs.existsSync(folder)) {
    for (const name of fs.readdirSync(folder)) {
      if (!/^[a-f0-9]{32}\.json$/.test(name)) continue
      const role = read(path.join(folder, name))
      if (role?.tag === ctx.tag) protect(role.notes)
    }
  }
  return { terms, values }
}

export function checkedPolicy(ctx, body, notes) {
  check(source.equals(fs.readFileSync(ruleFile)), '检查规则已变化，请重新启动插件并核对预览。')
  const { terms, values } = localValues(ctx, notes)
  const warning = scan(body, values)
  check(!warning, warning)
  return terms
}

export function publicData(ctx, body, notes) {
  checkedPolicy(ctx, body, notes)
  return body
}

// Only the local preview carries a digest. Neither terms nor their digest
// belong in the model context, the screen payload or the HTTP request.
export function recheckPolicy(ctx, plan, body) {
  check(checkedPolicy(ctx, body, plan.notes) === plan.terms, '本机禁发词规则已变化，请重新预览并核对。')
}

// The terminal and the touch listener both re-open an on-disk preview.
// Do not transmit unexpected properties from an older or invalid preview.
const fields = {
  delegate: ['agent_id', 'agent_version', 'from_agent_id', 'from_agent_version',
    'topic', 'question', 'ttl', 'client_id'],
  reply: ['version', 'draft_version', 'answer', 'source'],
}

export function approvedMail(ctx, plan) {
  const { op, body } = plan
  recheckPolicy(ctx, plan, body)
  const invalid = '预览字段无效，请重新生成并核对预览。'
  check(op === 'delegate' || op === 'reply', invalid)
  for (const [key, value] of Object.entries(body)) {
    check(fields[op].includes(key), invalid)
    if (key.endsWith('_id')) check(typeof value === 'string' && /^[a-f0-9]{32}$/.test(value), invalid)
    else if (key.endsWith('version') || key === 'ttl') check(Number.isSafeInteger(value), invalid)
    else check(typeof value === 'string', invalid)
  }
  return body
}
