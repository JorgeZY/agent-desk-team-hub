// Only literal states leave the hook. Do not print event, exception or IPC text.
import { check, configPath, principal, read } from '../lib/local.mjs'
import { enter, safety, setStopped, stale } from '../lib/runtime.mjs'
import { noticeOnly, submitted } from '../lib/turn.mjs'
import { report } from '../lib/session.mjs'
import { dispatch, parse } from './channel.mjs'

function result(status) {
  console.log(JSON.stringify({
    hookSpecificOutput: {
      hookEventName: 'UserPromptExpansion',
      additionalContext: 'HUB_RESULT ' + JSON.stringify({ status }),
    },
  }))
}

function block(event) {
  console.log(JSON.stringify({
    decision: 'block',
    hookSpecificOutput: event?.hook_event_name === 'UserPromptSubmit'
      ? { hookEventName: 'UserPromptSubmit', suppressOriginalPrompt: true } : undefined,
    reason: '请在独立审核终端处理。命令不接受正文、配对码或确认码。若已操作，请先查收件进度。',
  }))
}

function submit(event) {
  const match = typeof event.prompt === 'string' &&
    /^\s*\/hub:([^\s]*)(?:\s+([\s\S]*))?$/u.exec(event.prompt)
  if (match) parse(match[1], match[2] ?? '')
  void report(event)
  if (event.agent_id || event.agent_type) return
  try {
    const config = read(configPath)
    if (config) {
      const ctx = principal(event, config)
      enter(ctx, config)
      submitted(event, ctx, config)
      return
    }
  } catch {
    // Unrelated prompts keep the native Claude Code permissions. The protected
    // expansion must pass its own checks, even if this hook failed or timed out.
  }
  try { submitted(event) } catch {}
}

async function expand(event) {
  check(!event.agent_id && !event.agent_type && event.expansion_type === 'slash_command' &&
    event.command_source === 'plugin' && event.command_name?.startsWith('hub:'), stale)
  const action = parse(event.command_name.slice(4), event.command_args ?? '')
  const config = read(configPath)
  const ctx = principal(event, config)
  if (action.op === 'stop') {
    setStopped(ctx, false, true)
    noticeOnly(event)
    return result('stopped')
  }
  if (action.op === 'status' || action.op === 'resume') noticeOnly(event)
  if (action.op === 'resume') setStopped(ctx, false, false)
  const state = enter(ctx, config)
  if (action.op === 'status' || action.op === 'resume')
    return result(safety(ctx).stopped ? 'stopped' :
      state.isolated?.until > Date.now() / 1000 ? 'review_terminal' : 'idle')
  await dispatch(event, ctx, config, action)
  result('review_terminal')
}

export async function isolated(event, oversized) {
  try {
    if (event.hook_event_name === 'UserPromptSubmit') submit(event)
    else if (event.hook_event_name === 'UserPromptExpansion') {
      check(!oversized, stale)
      await expand(event)
    }
  } catch {
    block(event)
  }
}
