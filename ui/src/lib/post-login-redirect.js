import { buildTenantRoutes, parseRouteOrgId } from '../components/navigation/nav-routes'
import { setActiveOrgIdCache } from './active-org-id'
import { getStoredValue, setStoredValue } from './product-storage-keys.js'
import { sanitizeInternalPath } from './safe-internal-path'

const LAST_ORG_SUFFIX = 'last-org-id'

export const getLastSelectedOrgId = () => getStoredValue(localStorage, LAST_ORG_SUFFIX)

export const rememberSelectedOrgId = (orgId) => {
  const trimmed = String(orgId || '').trim()
  if (!trimmed) return
  setStoredValue(localStorage, LAST_ORG_SUFFIX, trimmed)
}

/**
 * Resolve tenant destination after email login from /api/auth/me grants.
 * @param {object | null | undefined} profile
 * @returns {{ path: string, orgId?: string, reason?: string }}
 */
export const resolvePostLoginDestination = (profile, preferredOrgId = '') => {
  if (profile?.must_change_password) {
    return { path: '/change-password' }
  }
  if (profile?.mfa_enrollment_required) {
    return { path: '/enroll-mfa' }
  }
  if (profile?.is_platform_admin) {
    return { path: '/admin' }
  }
  const grants = Array.isArray(profile?.org_grants)
    ? profile.org_grants.filter((orgId) => String(orgId || '').trim())
    : []
  if (grants.length === 0) {
    return { path: '/login/welcome', reason: 'no_org_grants' }
  }
  if (grants.length === 1) {
    const orgId = grants[0]
    setActiveOrgIdCache(orgId)
    rememberSelectedOrgId(orgId)
    return { path: buildTenantRoutes(orgId).home, orgId }
  }
  const preferred = String(preferredOrgId || '').trim() || getLastSelectedOrgId()
  if (preferred && grants.includes(preferred)) {
    setActiveOrgIdCache(preferred)
    rememberSelectedOrgId(preferred)
    return { path: buildTenantRoutes(preferred).home, orgId: preferred }
  }
  return { path: '/login/select-org' }
}

/**
 * Keep a deep-link only when it belongs to the account that just signed in.
 * A previous session can leave /login with another person's page in history state.
 */
export const resolveSignedInRedirect = (profile, from, preferredOrgId = '') => {
  const destination = resolvePostLoginDestination(profile, preferredOrgId)
  if (profile?.must_change_password || profile?.mfa_enrollment_required) {
    return destination.path
  }
  const candidate = sanitizeInternalPath(from, '')
  if (!candidate || candidate.startsWith('/login')) {
    return destination.path
  }
  if (profile?.is_platform_admin) {
    return candidate.startsWith('/admin') ? candidate : destination.path
  }
  if (candidate.startsWith('/admin')) {
    return destination.path
  }
  const routeOrgId = parseRouteOrgId(candidate.split('?')[0])
  const grants = Array.isArray(profile?.org_grants) ? profile.org_grants : []
  if (routeOrgId && !grants.includes(routeOrgId)) {
    return destination.path
  }
  return candidate
}
