// Metadata takes a direct, signed loopback path even without a TeamHub account.
// Never forward hook stdin, prompts, transcript paths, assistant text or tool results.
import path from 'node:path'
import { sessionChannel, token } from './control.mjs'
import { hash } from './local.mjs'

const permissions = new Set(['Bash', 'PowerShell', 'Read', 'Write', 'Edit'])
const question = 'AskUserQuestion'
const tools = new Set([...permissions, question])
const lifecycle = new Set(['SessionStart', 'UserPromptSubmit', 'Stop', 'StopFailure', 'SessionEnd'])
const toolEvents = new Set(['PreToolUse', 'PermissionRequest', 'PostToolUse', 'PostToolUseFailure'])
const id = (s) => (typeof s === 'string' && s.length && s.length <= 4096 ? hash(s).slice(0, 24) : undefined)

function sorted(value) {
  if (Array.isArray(value)) return value.map(sorted)
  if (!value || typeof value !== 'object') return value
  return Object.fromEntries(Object.keys(value).sort().map((k) => [k, sorted(value[k])]))
}

// PermissionRequest may omit the use ID and expand relative paths. This digest
// is only for dismissing obsolete cards, never for authorizing a decision.
function inputId(call, cwd) {
  const name = call.tool_name
  let input = call.tool_input
  if (!tools.has(name) || !input || typeof input !== 'object' || Array.isArray(input)) return
  if (['Read', 'Write', 'Edit'].includes(name) && cwd && typeof input.file_path === 'string') {
    const paths = /^(?:[a-z]:|\\\\)/i.test(cwd) ? path.win32 : path.posix
    input = { ...input, file_path: paths.resolve(cwd, input.file_path) }
  }
  return hash(JSON.stringify([name, sorted(input)])).slice(0, 24)
}

function metadata(e, created) {
  const sid = id(e.session_id)
  if (!sid || e.agent_id || e.agent_type) return
  const name = e.hook_event_name
  const cwd = typeof e.cwd === 'string' ? e.cwd : ''
  const info = {
    session_id: 'claude-' + sid,
    turn_id: id(e.prompt_id),
    project: cwd.split(/[\\/]/).filter(Boolean).pop()?.slice(0, 127),
    hook_event_name: name,
    created,
    pid: process.ppid,
  }
  if (name === 'SessionStart' && ['startup', 'resume', 'clear', 'compact'].includes(e.source))
    info.source = e.source
  if (lifecycle.has(name)) return info
  if (name === 'PostToolBatch') {
    const calls = Array.isArray(e.tool_calls) ? e.tool_calls.filter((c) => tools.has(c?.tool_name)).slice(0, 64) : []
    if (!calls.length) return
    info.completed_tool_uses = calls.map((c) => id(c.tool_use_id)).filter(Boolean)
    info.completed_tool_inputs = calls.map((c) => inputId(c, cwd)).filter(Boolean)
    return info
  }
  if (!toolEvents.has(name) || !tools.has(e.tool_name)) return
  info.tool_name = e.tool_name
  info.tool_use_id = id(e.tool_use_id)
  info.tool_input_id = inputId(e, cwd)
  return info
}

export async function report(event, created = Math.floor(performance.timeOrigin * 1000)) {
  try {
    if (process.env.AGENT_DESK_SESSION === 'off') return
    const send = sessionChannel() // No key, no connection attempt or input hashing.
    const info = metadata(event, created)
    if (!info) return
    const { ticket } = await send(info)
    const approval = info.hook_event_name === 'PermissionRequest' && permissions.has(info.tool_name)
    const asking = info.hook_event_name === 'PreToolUse' && info.tool_name === question
    if ((!approval && !asking) || !token.test(ticket)) return
    const detail = { ticket, tool_input: event.tool_input }
    if (approval) detail.cwd = event.cwd
    if (Buffer.byteLength(JSON.stringify(detail)) > 16384) return
    const { hookSpecificOutput: result } = await send(detail, true)
    if (result?.hookEventName !== info.hook_event_name) return
    if (approval && ['allow', 'deny'].includes(result.decision?.behavior)) {
      const decision = { behavior: result.decision.behavior }
      if (decision.behavior === 'deny') decision.message = 'Denied by the user on Agent Desk.'
      return { hookSpecificOutput: { hookEventName: 'PermissionRequest', decision } }
    }
    if (asking && result.permissionDecision === 'allow' && result.updatedInput?.answers)
      return {
        hookSpecificOutput: {
          hookEventName: 'PreToolUse',
          permissionDecision: 'allow',
          updatedInput: { ...event.tool_input, answers: result.updatedInput.answers },
        },
      }
  } catch {
    // Disconnected Bridge, stale ticket or unsupported action: Claude keeps control.
  }
}
