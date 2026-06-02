import { parseApiDetail } from '../studio/api-errors'
import { getActiveOrgId } from './active-org-id'

export const buildApiHeaders = (headers = {}, includeJson = true) => {
  const next = { ...headers }
  const orgId = getActiveOrgId()
  if (orgId && !next['X-Org-Id']) {
    next['X-Org-Id'] = orgId
  }
  if (includeJson && !next['Content-Type'] && !(next instanceof Headers && next.has('Content-Type'))) {
    next['Content-Type'] = 'application/json'
  }
  return next
}

const reportApiFailure = (path, method, status, message) => {
  const line = `API ${method} ${path} → ${status}: ${message}`
  console.error(line)
}

const parseErrorResponse = async (res, path, method) => {
  let message = res.statusText || 'Request failed'
  const bodyText = await res.text()
  if (bodyText) {
    try {
      const err = JSON.parse(bodyText)
      message = parseApiDetail(err.detail)
    } catch {
      message = bodyText.slice(0, 500)
    }
  }
  reportApiFailure(path, method, res.status, message)
  throw new Error(message)
}

/**
 * JSON API request (relative /api paths).
 */
export const requestJson = async (path, options = {}) => {
  const method = options.method || 'GET'
  const res = await fetch(path, {
    ...options,
    headers: buildApiHeaders(options.headers || {}),
  })
  if (!res.ok) {
    await parseErrorResponse(res, path, method)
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
    headers: buildApiHeaders(options.headers || {}, false),
    body: formData,
  })
  if (!res.ok) {
    const method = options.method || 'POST'
    const text = await res.text()
    let message = text || res.statusText
    try {
      const parsed = JSON.parse(text)
      message = parseApiDetail(parsed.detail)
    } catch (e) {
      if (e instanceof Error && e.message !== text) {
        reportApiFailure(path, method, res.status, e.message)
        throw e
      }
    }
    reportApiFailure(path, method, res.status, message)
    throw new Error(message)
  }
  return res.json()
}
