import { requestJson } from '../../lib/api-client'
import { benchHealth, benchStatus } from '../../studio/bench-api'

/** @returns {Promise<{ health: object, status: object | null }>} */
export async function fetchDashboardStatus(playgroundMode, vendorMode) {
  if (playgroundMode) {
    const [health, status] = await Promise.all([
      benchHealth(),
      benchStatus().catch(() => null),
    ])
    return { health, status }
  }
  const health = await requestJson('/api/health')
  if (vendorMode) {
    return { health, status: null }
  }
  const status = await requestJson('/api/status').catch(() => null)
  return { health, status }
}

export function dashboardTitle(playgroundMode, vendorMode) {
  if (playgroundMode) return 'Playground status'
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
