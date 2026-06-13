/**
 * Consume POST streaming generate/query endpoints (SSE: data: {type, text?, ...}).
 */

import { fetchWithAuthRetry } from '../lib/api-client'
import { ApiHttpError } from '../lib/api-http-error'
import { parseApiDetail } from './api-errors'

export { STREAM_TIMEOUT_MS } from '../hooks/useStreamAbort'

const parseSseChunk = (chunk, handlers) => {
  let terminalEventReceived = false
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
      terminalEventReceived = true
      handlers.onDone(payload)
    } else if (payload.type === 'error') {
      terminalEventReceived = true
      handlers.onError(String(payload.error || payload.detail || 'Generation failed'))
    }
  }
  return terminalEventReceived
}

export const consumeGenerateStream = async (url, body, handlers, options = {}) => {
  const res = await fetchWithAuthRetry({
    url,
    init: {
      method: 'POST',
      body: JSON.stringify(body),
      signal: options.signal,
      headers: options.headers,
    },
    includeJson: true,
  })
  if (!res.ok) {
    const bodyText = await res.text()
    let message = `Generation failed (${res.status})`
    let parsedBody = null
    if (bodyText) {
      try {
        parsedBody = JSON.parse(bodyText)
        message = parseApiDetail(parsedBody.detail)
      } catch {
        message = bodyText.slice(0, 500)
      }
    }
    throw new ApiHttpError(message, { status: res.status, body: parsedBody })
  }
  if (!res.body) {
    throw new Error('Streaming not supported in this browser')
  }
  const reader = res.body.getReader()
  const decoder = new TextDecoder()
  let buffer = ''
  let terminalEventReceived = false
  while (true) {
    const { done, value } = await reader.read()
    if (done) break
    buffer += decoder.decode(value, { stream: true })
    const parts = buffer.split('\n\n')
    buffer = parts.pop() || ''
    for (const part of parts) {
      if (parseSseChunk(part, handlers)) {
        terminalEventReceived = true
      }
    }
  }
  if (buffer.trim()) {
    if (parseSseChunk(buffer, handlers)) {
      terminalEventReceived = true
    }
  }
  if (!terminalEventReceived) {
    handlers.onError('Stream ended unexpectedly')
  }
}
