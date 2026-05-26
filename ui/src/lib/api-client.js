import { parseApiDetail } from '../studio/api-errors'

const activeOrgIdFromSession = () => {
  try {
    return sessionStorage.getItem('rag-studio:active-org-id') || ''
  } catch {
    return ''
  }
}

const buildHeaders = (headers = {}, includeJson = true) => {
  const next = { ...headers }
  const orgId = activeOrgIdFromSession()
  if (orgId && !next['X-Org-Id']) {
    next['X-Org-Id'] = orgId
  }
  if (includeJson && !next['Content-Type'] && !(next instanceof Headers && next.has('Content-Type'))) {
    next['Content-Type'] = 'application/json'
  }
  return next
}

const parseErrorResponse = async (res) => {
  const err = await res.json().catch(() => ({ detail: res.statusText }))
  throw new Error(parseApiDetail(err.detail))
}

/**
 * JSON API request (relative /api paths).
 */
export const requestJson = async (path, options = {}) => {
  const res = await fetch(path, {
    ...options,
    headers: buildHeaders(options.headers || {}),
  })
  if (!res.ok) {
    await parseErrorResponse(res)
  }
  return res.json()
}

/** @deprecated alias — use requestJson */
export const request = requestJson

/**
 * Multipart/form-data upload (no JSON Content-Type).
 */
export const requestForm = async (path, formData, options = {}) => {
  const res = await fetch(path, {
    method: 'POST',
    ...options,
    headers: buildHeaders(options.headers || {}, false),
    body: formData,
  })
  if (!res.ok) {
    const text = await res.text()
    try {
      const parsed = JSON.parse(text)
      throw new Error(parseApiDetail(parsed.detail))
    } catch (e) {
      if (e instanceof Error && e.message !== text) {
        throw e
      }
      throw new Error(text || res.statusText)
    }
  }
  return res.json()
}
