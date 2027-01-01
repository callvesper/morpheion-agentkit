/** Count occurrences, not unique files. The route may re-encode an attachment. */
function encoded(block) {
  const bytes = block.attachment?.bytes
  return Number.isSafeInteger(bytes) && bytes > 0 ? 4 * Math.ceil(bytes / 3) : 0
}

export function imageContext(messages, limits) {
  let count = 0, bytes = 0
  for (const message of messages) {
    for (const block of message.content) {
      if (block.type !== 'image' || block.offloaded) continue
      count++
      bytes += encoded(block)
    }
  }
  return {retained_images:count, estimated_base64_bytes:bytes,
    max_images:limits.maxImages, max_estimated_bytes:limits.maxBytes}
}

/** The host persists omissions as projections. Never change an attachment or rewrite a message. */
export async function preflight(session, incoming, limits, signal) {
  const total = imageContext([...session.deriveMessages(), ...incoming], limits)
  let count = total.retained_images, bytes = total.estimated_base64_bytes
  if (count <= limits.maxImages && bytes <= limits.maxBytes) return
  // Batch old previews in one projection instead of breaking the prompt prefix on each new read.
  const goalCount = count > limits.maxImages ? Math.floor(limits.maxImages * .6) : limits.maxImages
  const goalBytes = bytes > limits.maxBytes ? Math.floor(limits.maxBytes * .6) : limits.maxBytes
  const seq = session.seq
  const events = await session.readEvents()
  if (signal.aborted || session.seq !== seq) return
  const reads = new Set()
  for (const event of events) {
    if (event.type === 'tool/call' && event.data.name === 'read_image') reads.add(event.data.callId)
  }
  const nodes = session.surface.nodes
  // The newest batch must reach the model at least once. A fork owns no inherited reads.
  const lastReply = nodes.findLast(n => events[n]?.type === 'assistant/message')
  if (lastReply === undefined) return
  const targets = []
  for (const n of nodes) {
    if (count <= goalCount && bytes <= goalBytes) break
    const event = events[n]
    if (n >= lastReply || event?.type !== 'tool/result' || !session.isOwnSeq(n)) continue
    const msg = session.deriveEventMessage(event)
    if (!msg || msg.isError || !reads.has(msg.toolCallId)) continue
    const imageIndexes = []
    let index = 0
    for (const block of msg.content) {
      if (block.type !== 'image') continue
      if (!block.offloaded && (count > goalCount || bytes > goalBytes)) {
        imageIndexes.push(index)
        count--
        bytes -= encoded(block)
      }
      index++
    }
    if (imageIndexes.length) targets.push({seq:n,imageIndexes})
  }
  // Leave an unsatisfiable request to the route's own policy. Never drop a fresh or user image here.
  if (targets.length && count <= limits.maxImages && bytes <= limits.maxBytes && !signal.aborted) {
    session.append('image/offload', {targets})
  }
}

export function installBudget(ctx, limits) {
  if (!limits || typeof ctx.inject !== 'function') return
  if (![limits.maxImages, limits.maxBytes].every(n => Number.isSafeInteger(n) && n > 0)) {
    throw Error('imageBudget.maxImages 与 maxBytes 应为正整数')
  }
  ctx.inject(['sessions'], scope => {
    scope.on('agent/pre-step', async ({agent,signal}, next) => {
      const decision = await next()
      if (decision.kind === 'enter' && !signal.aborted &&
          scope.tools.get('morpheion_agentkit_search',agent) &&
          scope.sessions.messageProjections?.some(p => p.type === 'image/offload')) {
        await preflight(agent.session, decision.messages, limits, signal)
      }
      return decision
    })
  })
}
