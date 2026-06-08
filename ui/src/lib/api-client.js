import { refreshSession } from '../studio/auth-api'
import { parseApiDetail } from '../studio/api-errors'
import { buildApiHeaders } from './api-headers'
import { clearAuthSession, hasAuthSession, isAccessTokenExpired } from './auth-session'

export { buildApiHeaders } from './api-headers'

let refreshInFlight = null

const ensureAccessToken = async () => {
  if (!hasAuthSession()) return
  if (!isAccessTokenExpired()) return
  if (!refreshInFlight) {
    refreshInFlight = refreshSession().finally(() => {
      refreshInFlight = null
    })
  }
  await refreshInFlight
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
export const requestJson = async (path, options = {}, allowRetry = true) => {
  const method = options.method || 'GET'
  await ensureAccessToken()
  const res = await fetch(path, {
    ...options,
    headers: buildApiHeaders(options.headers || {}),
  })
  if (res.status === 401 && allowRetry && hasAuthSession() && !path.startsWith('/api/auth/')) {
    try {
      await refreshSession()
    } catch {
      clearAuthSession()
      await parseErrorResponse(res, path, method)
    }
    return requestJson(path, options, false)
  }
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
