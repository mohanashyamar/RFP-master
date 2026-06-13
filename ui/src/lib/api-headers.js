import { getActiveOrgId } from './active-org-id'
import { getAccessToken } from './auth-session'

/** Identity endpoints — Bearer token only, no tenant org header. */
export const buildAuthHeaders = (headers = {}, includeJson = true) => {
  const next = { ...headers }
  const token = getAccessToken()
  if (token && !next.Authorization && !(next instanceof Headers && next.has('Authorization'))) {
    next.Authorization = `Bearer ${token}`
  }
  if (includeJson && !next['Content-Type'] && !(next instanceof Headers && next.has('Content-Type'))) {
    next['Content-Type'] = 'application/json'
  }
  return next
}

export const buildApiHeaders = (headers = {}, includeJson = true) => {
  const next = { ...headers }
  const token = getAccessToken()
  if (token && !next.Authorization && !(next instanceof Headers && next.has('Authorization'))) {
    next.Authorization = `Bearer ${token}`
  }
  const orgId = getActiveOrgId()
  if (orgId && !next['X-Org-Id']) {
    next['X-Org-Id'] = orgId
  }
  if (includeJson && !next['Content-Type'] && !(next instanceof Headers && next.has('Content-Type'))) {
    next['Content-Type'] = 'application/json'
  }
  return next
}
