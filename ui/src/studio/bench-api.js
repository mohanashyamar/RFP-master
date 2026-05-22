/** Bench playground API — isolated vector_db/_bench (not product libraries). */

const benchJson = async (path, options = {}) => {
  const { signal, headers: extraHeaders, ...restOptions } = options
  const res = await fetch(path, {
    headers: { 'Content-Type': 'application/json', ...extraHeaders },
    signal,
    ...restOptions,
  })
  const data = await res.json().catch(() => ({}))
  if (!res.ok) {
    const detail = data.detail
    const msg = typeof detail === 'string' ? detail : JSON.stringify(detail)
    throw new Error(msg || `Request failed (${res.status})`)
  }
  return data
}

export const benchHealth = (options = {}) => benchJson('/api/bench/health', options)
export const benchStatus = (options = {}) => benchJson('/api/bench/status', options)
export const benchSearch = (body, options = {}) =>
  benchJson('/api/bench/search', {
    method: 'POST',
    body: JSON.stringify(body),
    ...options,
  })
export const benchGenerate = (body, options = {}) =>
  benchJson('/api/bench/generate', {
    method: 'POST',
    body: JSON.stringify(body),
    ...options,
  })
export const benchValidateCombo = (embedding_model, reranker_model, options = {}) =>
  benchJson('/api/bench/models/validate-combo', {
    method: 'POST',
    body: JSON.stringify({ embedding_model, reranker_model }),
    ...options,
  })
export const benchProbeModel = (model_id, load_weights = false, options = {}) =>
  benchJson('/api/bench/models/probe', {
    method: 'POST',
    body: JSON.stringify({ model_id, load_weights }),
    ...options,
  })
