/**
 * Consume POST streaming generate/query endpoints (SSE: data: {type, text?, ...}).
 */

import { buildApiHeaders } from '../lib/api-client'

const parseSseChunk = (chunk, handlers) => {
  for (const line of chunk.split('\n')) {
    const trimmed = line.trim()
    if (!trimmed.startsWith('data:')) continue
    const raw = trimmed.slice(5).trim()
    if (!raw) continue
    let payload
    try {
      payload = JSON.parse(raw)
    } catch {
      continue
    }
    if (payload.type === 'token' && payload.text != null) {
      handlers.onToken(String(payload.text))
    } else if (payload.type === 'done') {
      handlers.onDone(payload)
    } else if (payload.type === 'error') {
      handlers.onError(String(payload.error || 'Generation failed'))
    }
  }
}

export const consumeGenerateStream = async (url, body, handlers, options = {}) => {
  const res = await fetch(url, {
    method: 'POST',
    headers: buildApiHeaders({}, true),
    body: JSON.stringify(body),
    signal: options.signal,
  })
  if (!res.ok) {
    const parsed = await res.json().catch(() => ({}))
    const detail = parsed.detail
    const msg = typeof detail === 'string' ? detail : JSON.stringify(detail)
    throw new Error(msg || `Generation failed (${res.status})`)
  }
  if (!res.body) {
    throw new Error('Streaming not supported in this browser')
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split('\n\n')
    buffer = parts.pop() || ''
    for (const part of parts) {
      parseSseChunk(part, handlers)
    }
  }
  if (buffer.trim()) {
    parseSseChunk(buffer, handlers)
  }
}
