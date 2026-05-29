/** In-memory + sessionStorage cache for X-Org-Id (read synchronously by api-client). */

const STORAGE_KEY = 'rag-studio:active-org-id'

let memoryOrgId = ''

try {
  memoryOrgId = sessionStorage.getItem(STORAGE_KEY) || ''
} catch {
  memoryOrgId = ''
}

export const getActiveOrgId = () => memoryOrgId

export const setActiveOrgIdCache = (orgId) => {
  memoryOrgId = orgId || ''
  try {
    if (orgId) {
      sessionStorage.setItem(STORAGE_KEY, orgId)
    } else {
      sessionStorage.removeItem(STORAGE_KEY)
    }
  } catch {
    /* ignore */
  }
}
