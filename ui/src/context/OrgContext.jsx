import PropTypes from 'prop-types'
import { createContext, useCallback, useContext, useLayoutEffect, useMemo, useState } from 'react'
import { useLocation, useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from './AuthContext'
import { parseRouteOrgId, remapTenantPathToOrg } from '../components/navigation/nav-routes'
import { getActiveOrgId, setActiveOrgIdCache } from '../lib/active-org-id'
import { listOrganizations } from '../studio/org-api'

const OrgContext = createContext(null)

export const OrgProvider = ({ children }) => {
  const location = useLocation()
  const routeOrgId = parseRouteOrgId(location.pathname)
  const navigate = useNavigate()
  const [activeOrgId, setActiveOrgId] = useState(() => routeOrgId || getActiveOrgId())
  const { isAuthenticated, isPlatformAdmin, orgGrants } = useAuth()

  const { data, refetch, isLoading } = useQuery({
    queryKey: ['organizations'],
    queryFn: listOrganizations,
    refetchInterval: 10_000,
  })

  const organizations = useMemo(() => {
    const all = data?.organizations || []
    if (!isAuthenticated || isPlatformAdmin) return all
    const allowed = new Set(orgGrants)
    return all.filter((org) => allowed.has(org.id))
  }, [data?.organizations, isAuthenticated, isPlatformAdmin, orgGrants])

  useLayoutEffect(() => {
    if (routeOrgId) {
      setActiveOrgIdCache(routeOrgId)
      if (routeOrgId !== activeOrgId) {
        setActiveOrgId(routeOrgId)
      }
      return
    }
    if (!organizations.length) return
    const exists = activeOrgId && organizations.some((o) => o.id === activeOrgId)
    const next = exists ? activeOrgId : organizations[0].id
    if (!next) return
    if (next !== getActiveOrgId()) {
      setActiveOrgIdCache(next)
    }
    if (next !== activeOrgId) {
      setActiveOrgId(next)
    }
  }, [organizations, activeOrgId, routeOrgId])

  const setActiveOrgIdPublic = useCallback(async (orgId, { navigate: shouldNavigate = true } = {}) => {
    if (!orgId) return
    setActiveOrgIdCache(orgId)
    setActiveOrgId(orgId)
    if (shouldNavigate && location.pathname.startsWith('/app/orgs/')) {
      const target = remapTenantPathToOrg(location.pathname, location.search, orgId)
      if (target !== `${location.pathname}${location.search}`) {
        navigate(target)
      }
    }
    await refetch()
  }, [location.pathname, location.search, navigate, refetch])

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
    }
  }, [organizations, activeOrgId, routeOrgId, data?.running_org_ids, setActiveOrgIdPublic, refetch, isLoading])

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
