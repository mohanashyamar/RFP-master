import { requestJson } from '../../lib/api-client'
import { ApiHttpError } from '../../lib/api-http-error'

export const API_OFFLINE_MESSAGE =
  'Cannot reach the API. Check that the server is running, then refresh.'

export const API_OFFLINE_DEV_HINT =
  'Start the server with: uvicorn api.main:app --host 0.0.0.0 --port 8000'

const isNetworkError = (error) =>
  error instanceof TypeError && /fetch|network/i.test(String(error.message || ''))

export function resolveDashboardLoadError(error) {
  if (!error) {
    return null
  }
  if (error instanceof ApiHttpError) {
    if (error.isAuthError) {
      return 'Session expired. Please sign in again.'
    }
    if (error.isForbidden) {
      return 'You do not have permission to view platform status.'
    }
    if (error.status >= 500) {
      return 'The API returned a server error. Try again or contact an administrator.'
    }
    if (error.isNotFound) {
      return null
    }
    return error.message || 'Request failed'
  }
  if (isNetworkError(error)) {
    return API_OFFLINE_MESSAGE
  }
  return error.message || API_OFFLINE_MESSAGE
}

/** @returns {Promise<{ health: object, status: object | null, statusError: Error | null }>} */
export async function fetchDashboardStatus(vendorMode) {
  const health = await requestJson('/api/health')
  if (vendorMode) {
    return { health, status: null, statusError: null }
  }
  try {
    const status = await requestJson('/api/status')
    return { health, status, statusError: null }
  } catch (statusError) {
    return {
      health,
      status: null,
      statusError: statusError instanceof Error ? statusError : new Error(String(statusError)),
    }
  }
}

export function dashboardTitle(vendorMode) {
  if (vendorMode) return 'Tenants'
  return 'Home — platform status'
}

export function formatChunkCount(chunkCount) {
  if (chunkCount == null) return '—'
  return chunkCount.toLocaleString()
}

export function isApiReachable(health) {
  return health?.status === 'ok' || health?.status === 'degraded'
}
