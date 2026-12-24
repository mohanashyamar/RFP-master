import { AuthApiError, refreshSession } from '../studio/auth-api'
import { parseApiDetail } from '../studio/api-errors'
import { resolveApiUrl } from './api-base-url'
import { buildApiHeaders } from './api-headers'
import { getActiveOrgId } from './active-org-id'
import { ApiHttpError } from './api-http-error'
import { clearAuthSession, getRefreshToken, hasAuthSession, isAccessTokenExpired } from './auth-session'

export { buildApiHeaders } from './api-headers'
export { ApiHttpError } from './api-http-error'
export { resolveApiUrl } from './api-base-url'

let refreshInFlight = null

export const ensureAccessToken = async () => {
  if (!hasAuthSession()) return
  if (!isAccessTokenExpired()) return
  if (!refreshInFlight) {
    refreshInFlight = refreshSession().finally(() => {
      refreshInFlight = null
    })
  }
  await refreshInFlight
}

/** API failures are logged server-side and streamed to LogPanel via SSE. */
const reportApiFailure = (_path, _method, _status, _message) => {}

const isAuthPath = (url) => String(url).includes('/api/auth/')

const resolveOrgSnapshot = (headers = {}) => {
  if (headers['X-Org-Id']) return headers['X-Org-Id']
  return getActiveOrgId() || ''
}

const buildRequestHeaders = (headers, includeJson, orgSnapshot) => {
  const next = { ...headers }
  if (orgSnapshot && !next['X-Org-Id']) {
    next['X-Org-Id'] = orgSnapshot
  }
  return buildApiHeaders(next, includeJson)
}

const throwFromResponse = async (res, path, method) => {
  let message = res.statusText || 'Request failed'
  let body = null
  const bodyText = await res.text()
  if (bodyText) {
    try {
      body = JSON.parse(bodyText)
      message = parseApiDetail(body.detail)
    } catch {
      message = bodyText.slice(0, 500)
    }
  }
  reportApiFailure(path, method, res.status, message)
  throw new ApiHttpError(message, { status: res.status, body })
}

/**
 * Authenticated fetch with proactive token refresh, deduplicated 401 retry, and frozen org header.
 */
export const fetchWithAuthRetry = async ({
  url,
  init = {},
  includeJson = true,
  allowRetry = true,
}) => {
  const method = init.method || 'GET'
  const orgSnapshot = resolveOrgSnapshot(init.headers || {})

  await ensureAccessToken()

  const resolvedUrl = resolveApiUrl(url)

  const doFetch = () =>
    fetch(resolvedUrl, {
      ...init,
      headers: buildRequestHeaders(init.headers || {}, includeJson, orgSnapshot),
    })

  let res = await doFetch()

  if (res.status === 401 && allowRetry && hasAuthSession() && !isAuthPath(url)) {
    try {
      if (getRefreshToken()) {
        if (!refreshInFlight) {
          refreshInFlight = refreshSession().finally(() => {
            refreshInFlight = null
          })
        }
        await refreshInFlight
      } else {
        await ensureAccessToken()
      }
    } catch (err) {
      const status = err instanceof AuthApiError ? err.status : 0
      if (status === 401 || status === 403) {
        clearAuthSession()
      }
      await throwFromResponse(res, url, method)
    }
    res = await doFetch()
  }

  return res
}

/**
 * JSON API request (relative /api paths).
 */
export const requestJson = async (path, options = {}, allowRetry = true) => {
  const { data } = await requestJsonWithMeta(path, options, allowRetry)
  return data
}

export const parseDesignEtag = (etag) => {
  if (!etag) return null
  const token = String(etag).trim()
  const weakPattern = /^W\/"(?<v>\d+)"$/
  const weakMatch = weakPattern.exec(token)
  if (weakMatch?.groups?.v) return Number(weakMatch.groups.v)
  const plainPattern = /^(?<v>\d+)$/
  const plainMatch = plainPattern.exec(token)
  if (plainMatch?.groups?.v) return Number(plainMatch.groups.v)
  return null
}

export const requestJsonWithMeta = async (path, options = {}, allowRetry = true) => {
  const res = await fetchWithAuthRetry({
    url: path,
    init: options,
    includeJson: true,
    allowRetry,
  })
  if (!res.ok) {
    await throwFromResponse(res, path, options.method || 'GET')
  }
  const data = await res.json()
  const etag = res.headers.get('ETag')
  const designVersion = parseDesignEtag(etag) ?? data?.design_version ?? data?.design?.design_version
  return { data, etag, designVersion }
}

/** @deprecated alias — use requestJson */
export const request = requestJson

/**
 * Multipart/form-data upload (no JSON Content-Type).
 */
export const requestForm = async (path, formData, options = {}) => {
  const res = await fetchWithAuthRetry({
    url: path,
    init: {
      method: 'POST',
      ...options,
      body: formData,
    },
    includeJson: false,
  })
  if (!res.ok) {
    await throwFromResponse(res, path, options.method || 'POST')
  }
  return res.json()
}

/** Authenticated SSE subscription (EventSource cannot send Authorization headers). */
export const subscribeAuthenticatedSse = async (path, { signal, onEvent, onError }) => {
  await ensureAccessToken()
  const res = await fetchWithAuthRetry({
    url: path,
    init: { signal, headers: { Accept: 'text/event-stream' } },
    includeJson: false,
  })
  if (!res.ok || !res.body) {
    throw new ApiHttpError('SSE connection failed', { status: res.status })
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
      const dataLine = part.split('\n').find((line) => line.startsWith('data:'))
      if (dataLine && onEvent) {
        onEvent(dataLine.slice(5).trim())
      }
    }
  }
  if (onError) onError(new Error('SSE stream closed'))
}
