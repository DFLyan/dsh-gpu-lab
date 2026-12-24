// Raw Session events, not the compacted model surface, retain the original call and prompt.
const identifier = value => typeof value === 'string' && /^[^\s\x00-\x1f\x7f]{1,512}$/u.test(value)
const ordinal = value => Number.isSafeInteger(value) && value >= 0

function decoded(text) {
  if (typeof text !== 'string' || text.length > 65536) return null
  try { return JSON.parse(text) } catch { return null }
}

function registration(data, task) {
  const message = data.message
  if (data.error || message?.isError || message?.role !== 'tool' || message.source?.kind !== 'tool' ||
      message.source.callId !== message.toolCallId || message.content?.length !== 1) return false
  const block = message.content[0]
  const result = block?.type === 'text' && decoded(block.text)
  return result?.id === task.id && result.session === task.session && result.created === task.created
}

function locate(observation, task, sessionId, signal) {
  const {header, events, inheritedEventCount = 0} = observation
  if (header?.id !== sessionId || !Array.isArray(events) || !ordinal(inheritedEventCount) ||
      events.length - inheritedEventCount > 100000) return null
  const anchor = task.origin
  let turn, prompt, found, budget = 2 * 1024 * 1024
  const calls = new Map()
  // Never resolve a copied parent call, an earlier turn, or a synthetic user-role notice.
  for (let index = inheritedEventCount; index < events.length; index++) {
    const {type, data, seq, surfaceOp} = events[index]
    if (signal.aborted || seq !== index) return null
    if (type === 'turn/start' || type === 'turn/end') {
      turn = type === 'turn/start' ? data.turn : undefined
      prompt = undefined
      calls.clear()
    } else if (type === 'user/message' && data.source?.kind === 'user' && surfaceOp === 'append') {
      prompt = identifier(data.id) && data.role === 'user' ? {sessionId, seq, eventId:seq, messageId:data.id} : null
    } else if (type === 'tool/call' && data.name === 'gpu_lab' && ordinal(turn) && data.turn === turn &&
               ordinal(data.step) && identifier(data.callId) && (!anchor || anchor.callId === data.callId)) {
      budget -= data.arguments?.length || 0
      if (budget < 0) return null
      const args = decoded(data.arguments)
      if (args?.action !== (anchor?.action ?? 'register')) continue
      if (args.action !== 'register' && args.id !== task.id) continue
      const target = prompt && {...prompt, turn, callId:data.callId}
      if (anchor) {
        // For new plans the trusted worker stored this exact execution identity on commit.
        // The result event need not have been published yet.
        if (found || !target) return null
        found = target
      } else {
        const key = `${data.step}:${data.callId}`
        if (calls.has(key)) return null
        calls.set(key, target)
      }
    } else if (!anchor && type === 'tool/result' && data.turn === turn && ordinal(data.step)) {
      const key = `${data.step}:${data.message?.toolCallId}`
      if (!calls.has(key)) continue
      const target = calls.get(key)
      calls.delete(key)
      budget -= data.message?.content?.[0]?.text?.length || 0
      if (budget < 0) return null
      if (registration(data, task)) {
        if (found || !target) return null
        found = target
      }
    }
  }
  return found || null
}

/** Resolve only a server-selected stored task. No prompt, arguments or tool output leave this module. */
export async function resolveOrigin(ctx, task, signal) {
  // Some worker versions recorded an empty call ID when the runtime omitted it.
  // Only a registration can still be proved by the matching original result.
  if (task?.origin?.action === 'register' && task.origin.callId === '' && task.origin.session === task.session)
    task = {...task, origin:undefined}
  const anchor = task?.origin
  const sessionId = anchor ? anchor.session : task?.session
  if (signal?.aborted || !identifier(sessionId) || typeof task?.id !== 'string' || !/^[0-9a-f]{12}$/.test(task.id)) return null
  if (anchor ? !identifier(anchor.callId) || !['register','update','reserve'].includes(anchor.action) ||
      (anchor.action === 'register' && sessionId !== task.session) : !Number.isFinite(task.created)) return null
  const timeout = AbortSignal.timeout(3000)
  const stop = signal ? AbortSignal.any([signal, timeout]) : timeout
  let cancel
  try {
    const query = ctx.get('sessionQuery')
    if (!query?.observeSession) return null
    const lookup = async () => {
      const observation = await query.observeSession(sessionId, {signal:stop, projectionMode:'none'})
      try { return stop.aborted ? null : locate(observation, task, sessionId, stop) }
      finally { observation?.[Symbol.dispose]?.() }
    }
    // A slow provider may ignore cancellation: settle promptly and release any late lease.
    const cancelled = new Promise(resolve => {
      cancel = () => resolve(null)
      stop.addEventListener('abort', cancel, {once:true})
    })
    return await Promise.race([cancelled, lookup()])
  } catch { return null }
  finally { if (cancel) stop.removeEventListener('abort', cancel) }
}
