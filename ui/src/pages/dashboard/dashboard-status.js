import { requestJson } from '../../lib/api-client'

export const API_OFFLINE_MESSAGE =
  'Cannot reach API. Start the server with: uvicorn api.main:app --host 0.0.0.0 --port 8000'

export function resolveDashboardLoadError(error) {
  if (!error) {
    return null
  }
  return API_OFFLINE_MESSAGE
}

/** @returns {Promise<{ health: object, status: object | null }>} */
export async function fetchDashboardStatus(vendorMode) {
  const health = await requestJson('/api/health')
  if (vendorMode) {
    return { health, status: null }
  }
  const status = await requestJson('/api/status').catch(() => null)
  return { health, status }
}

export function dashboardTitle(vendorMode) {
  if (vendorMode) return 'Deployment overview'
  return 'Home — platform status'
}

export function formatChunkCount(chunkCount) {
  if (chunkCount == null) return '—'
  return chunkCount.toLocaleString()
}

export function isApiReachable(health) {
  return health?.status === 'ok' || health?.status === 'degraded'
}
