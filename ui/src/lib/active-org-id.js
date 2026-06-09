/** In-memory + sessionStorage cache for X-Org-Id (read synchronously by api-client). */

const STORAGE_KEY = 'rfp-product:active-org-id'
const LEGACY_STORAGE_KEY = 'rag-studio:active-org-id'

let memoryOrgId = ''

try {
  memoryOrgId = sessionStorage.getItem(STORAGE_KEY)
    || sessionStorage.getItem(LEGACY_STORAGE_KEY)
    || ''
  if (memoryOrgId && !sessionStorage.getItem(STORAGE_KEY)) {
    sessionStorage.setItem(STORAGE_KEY, memoryOrgId)
    sessionStorage.removeItem(LEGACY_STORAGE_KEY)
  }
} catch {
  memoryOrgId = ''
}

export const getActiveOrgId = () => memoryOrgId

export const setActiveOrgIdCache = (orgId) => {
  memoryOrgId = orgId || ''
  try {
    if (orgId) {
      sessionStorage.setItem(STORAGE_KEY, orgId)
      sessionStorage.removeItem(LEGACY_STORAGE_KEY)
    } else {
      sessionStorage.removeItem(STORAGE_KEY)
      sessionStorage.removeItem(LEGACY_STORAGE_KEY)
    }
  } catch {
    /* ignore */
  }
}
