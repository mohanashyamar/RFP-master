import PropTypes from 'prop-types'
import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useLayoutEffect,
  useMemo,
  useRef,
  useState,
} from 'react'
import { useLocation } from 'react-router-dom'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { consumeSessionEndReason } from '../lib/trial-session'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { useAuth } from './AuthContext'
import { parseRouteOrgId, remapTenantPathToOrg } from '../components/navigation/nav-routes'
import { getActiveOrgId, setActiveOrgIdCache } from '../lib/active-org-id'
import { ApiHttpError } from '../lib/api-http-error'
import { listOrganizations } from '../studio/org-api'

const OrgContext = createContext(null)

const shouldRetryOrganizationQuery = (failureCount, err) => {
  if (err instanceof ApiHttpError && err.isAuthError) return false
  return failureCount < 1
}

const syncActiveOrgFromRoute = (
  routeOrgId,
  activeOrgId,
  lastSyncedRouteOrgRef,
  userSelectedOrgRef,
  invalidateOrgScopedQueries,
) => {
  if (lastSyncedRouteOrgRef.current !== null && lastSyncedRouteOrgRef.current !== routeOrgId) {
    invalidateOrgScopedQueries().catch(() => {})
  }
  lastSyncedRouteOrgRef.current = routeOrgId
  userSelectedOrgRef.current = routeOrgId
  setActiveOrgIdCache(routeOrgId)
  return routeOrgId === activeOrgId ? activeOrgId : routeOrgId
}

const resolveActiveOrgWithoutRoute = (organizations, activeOrgId, userSelectedOrgRef) => {
  if (!organizations.length) return null
  const pending = userSelectedOrgRef.current
  if (pending && pending === activeOrgId && !organizations.some((o) => o.id === pending)) {
    return activeOrgId
  }
  if (pending && organizations.some((o) => o.id === pending)) {
    userSelectedOrgRef.current = ''
  }
  const exists = activeOrgId && organizations.some((o) => o.id === activeOrgId)
  return exists ? activeOrgId : organizations[0].id
}

export const OrgProvider = ({ children }) => {
  const location = useLocation()
  const queryClient = useQueryClient()
  const routeOrgId = parseRouteOrgId(location.pathname)
  const navigate = useSafeNavigate('/app/home')
  const [activeOrgId, setActiveOrgId] = useState(() => routeOrgId || getActiveOrgId())
  const userSelectedOrgRef = useRef('')
  const lastSyncedRouteOrgRef = useRef(null)
  const {
    isAuthenticated,
    isPlatformAdmin,
    orgGrants,
    expireSession,
    mustChangePassword,
    mfaEnrollmentRequired,
  } = useAuth()
  const accountReady = isAuthenticated && !mustChangePassword && !mfaEnrollmentRequired

  const {
    data,
    refetch,
    isLoading,
    isError,
    error,
  } = useQuery({
    queryKey: ['organizations'],
    queryFn: listOrganizations,
    refetchInterval: 10_000,
    enabled: accountReady,
    retry: shouldRetryOrganizationQuery,
  })

  useEffect(() => {
    if (!isError || !(error instanceof ApiHttpError) || !error.isAuthError) return
    expireSession()
    const reason = consumeSessionEndReason()
    const currentPath = `${location.pathname}${location.search || ''}`
    const params = new URLSearchParams()
    if (reason === 'trial_expired') params.set('reason', 'trial_expired')
    if (currentPath.startsWith('/') && !currentPath.startsWith('//') && !currentPath.startsWith('/login')) {
      params.set('next', currentPath)
    }
    const qs = params.toString()
    navigate(qs ? `/login?${qs}` : '/login', { replace: true, state: { from: currentPath } })
  }, [isError, error, expireSession, navigate, location.pathname, location.search])

  const organizations = useMemo(() => {
    const all = data?.organizations || []
    if (!isAuthenticated || isPlatformAdmin) return all
    const allowed = new Set(orgGrants)
    return all.filter((org) => allowed.has(org.id))
  }, [data?.organizations, isAuthenticated, isPlatformAdmin, orgGrants])

  const invalidateOrgScopedQueries = useCallback(async () => {
    await queryClient.cancelQueries()
    await queryClient.invalidateQueries()
  }, [queryClient])

  useLayoutEffect(() => {
    if (routeOrgId) {
      const next = syncActiveOrgFromRoute(
        routeOrgId,
        activeOrgId,
        lastSyncedRouteOrgRef,
        userSelectedOrgRef,
        invalidateOrgScopedQueries,
      )
      if (next !== activeOrgId) {
        setActiveOrgId(next)
      }
      return
    }
    const next = resolveActiveOrgWithoutRoute(organizations, activeOrgId, userSelectedOrgRef)
    if (!next) return
    if (next !== getActiveOrgId()) {
      setActiveOrgIdCache(next)
    }
    if (next !== activeOrgId) {
      setActiveOrgId(next)
    }
  }, [organizations, activeOrgId, routeOrgId, invalidateOrgScopedQueries])

  const setActiveOrgIdPublic = useCallback(async (orgId, { navigate: shouldNavigate = true } = {}) => {
    if (!orgId) return
    userSelectedOrgRef.current = orgId
    setActiveOrgIdCache(orgId)
    setActiveOrgId(orgId)
    await invalidateOrgScopedQueries()
    if (shouldNavigate && location.pathname.startsWith('/app/orgs/')) {
      const target = remapTenantPathToOrg(location.pathname, location.search, orgId)
      if (target !== `${location.pathname}${location.search}`) {
        navigate(target)
      }
    }
    await refetch()
  }, [location.pathname, location.search, navigate, refetch, invalidateOrgScopedQueries])

  const orgLoadError = useMemo(() => {
    if (!isError || error == null) return null
    if (error instanceof ApiHttpError && error.isAuthError) return null
    return error.message || 'Could not load organizations'
  }, [isError, error])

  const value = useMemo(() => {
    const resolved =
      (routeOrgId && organizations.some((o) => o.id === routeOrgId) && routeOrgId)
      || (activeOrgId && organizations.some((o) => o.id === activeOrgId) && activeOrgId)
      || organizations[0]?.id
      || ''
    return {
      organizations,
      activeOrgId: resolved,
      runningOrgIds: data?.running_org_ids || [],
      setActiveOrgId: setActiveOrgIdPublic,
      refetchOrganizations: refetch,
      isLoading,
      isOrgError: isError,
      orgLoadError,
    }
  }, [
    organizations,
    activeOrgId,
    routeOrgId,
    data?.running_org_ids,
    setActiveOrgIdPublic,
    refetch,
    isLoading,
    isError,
    orgLoadError,
  ])

  return <OrgContext.Provider value={value}>{children}</OrgContext.Provider>
}

OrgProvider.propTypes = {
  children: PropTypes.node.isRequired,
}

export const useOrg = () => {
  const ctx = useContext(OrgContext)
  if (!ctx) {
    throw new Error('useOrg must be used within OrgProvider')
  }
  return ctx
}
