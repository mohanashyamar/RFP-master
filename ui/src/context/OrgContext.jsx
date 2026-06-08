import PropTypes from 'prop-types'
import { createContext, useCallback, useContext, useLayoutEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { useAuth } from './AuthContext'
import { getActiveOrgId, setActiveOrgIdCache } from '../lib/active-org-id'
import { activateOrganization, listOrganizations } from '../studio/org-api'

const OrgContext = createContext(null)

export const OrgProvider = ({ children }) => {
  const [activeOrgId, setActiveOrgId] = useState(() => getActiveOrgId())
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
    if (!organizations.length) return
    const exists = activeOrgId && organizations.some((o) => o.id === activeOrgId)
    const next = exists ? activeOrgId : (data?.active_org_id || organizations[0].id)
    if (!next) return
    if (next !== getActiveOrgId()) {
      setActiveOrgIdCache(next)
    }
    if (next !== activeOrgId) {
      setActiveOrgId(next)
    }
  }, [organizations, activeOrgId, data?.active_org_id])

  const setActiveOrgIdPublic = useCallback(async (orgId) => {
    if (!orgId) return
    setActiveOrgIdCache(orgId)
    setActiveOrgId(orgId)
    await activateOrganization(orgId)
    await refetch()
  }, [refetch])

  const value = useMemo(() => {
    const resolved =
      (activeOrgId && organizations.some((o) => o.id === activeOrgId) && activeOrgId)
      || data?.active_org_id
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
  }, [organizations, activeOrgId, data?.active_org_id, data?.running_org_ids, setActiveOrgIdPublic, refetch, isLoading])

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
