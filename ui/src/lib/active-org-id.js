/** In-memory + sessionStorage cache for X-Org-Id (read synchronously by api-client). */

import { parseRouteOrgId } from '../components/navigation/nav-routes'
import { getStoredValue, setStoredValue } from './product-storage-keys.js'

const STORAGE_SUFFIX = 'active-org-id'

let memoryOrgId = getStoredValue(sessionStorage, STORAGE_SUFFIX) || ''

export const getActiveOrgId = () => memoryOrgId

export const setActiveOrgIdCache = (orgId) => {
  memoryOrgId = orgId || ''
  setStoredValue(sessionStorage, STORAGE_SUFFIX, memoryOrgId)
}

export const clearOrgContext = () => {
  setActiveOrgIdCache('')
}

/** Sync org cache from URL before React mounts (avoids TOCTOU on hard reload). */
export const initOrgFromRoute = () => {
  if (globalThis.window === undefined) return
  const routeOrgId = parseRouteOrgId(globalThis.window.location.pathname)
  if (routeOrgId) {
    setActiveOrgIdCache(routeOrgId)
  }
}
