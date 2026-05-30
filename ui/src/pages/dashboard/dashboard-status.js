import { requestJson } from '../../lib/api-client'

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
