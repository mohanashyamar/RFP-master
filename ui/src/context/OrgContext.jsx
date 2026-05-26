import PropTypes from 'prop-types'
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { activateOrganization, listOrganizations } from '../studio/org-api'

const STORAGE_KEY = 'rag-studio:active-org-id'

const OrgContext = createContext(null)

export const OrgProvider = ({ children }) => {
  const [activeOrgId, setActiveOrgIdState] = useState(() => {
    try {
      return sessionStorage.getItem(STORAGE_KEY) || ''
    } catch {
      return ''
    }
  })

  const { data, refetch, isLoading } = useQuery({
    queryKey: ['organizations'],
    queryFn: listOrganizations,
    refetchInterval: 10_000,
  })

  const organizations = data?.organizations || []

  useEffect(() => {
    if (!organizations.length) return
    const exists = organizations.some((o) => o.id === activeOrgId)
    const next = exists ? activeOrgId : (data?.active_org_id || organizations[0].id)
    if (next && next !== activeOrgId) {
      setActiveOrgIdState(next)
      try {
        sessionStorage.setItem(STORAGE_KEY, next)
      } catch {
        /* ignore */
      }
    }
  }, [organizations, activeOrgId, data?.active_org_id])

  const setActiveOrgId = useCallback(async (orgId) => {
    if (!orgId) return
    await activateOrganization(orgId)
    setActiveOrgIdState(orgId)
    try {
      sessionStorage.setItem(STORAGE_KEY, orgId)
    } catch {
      /* ignore */
    }
    await refetch()
  }, [refetch])

  const value = useMemo(
    () => ({
      organizations,
      activeOrgId: activeOrgId || organizations[0]?.id || '',
      runningOrgIds: data?.running_org_ids || [],
      setActiveOrgId,
      refetchOrganizations: refetch,
      isLoading,
    }),
    [organizations, activeOrgId, data?.running_org_ids, setActiveOrgId, refetch, isLoading],
  )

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
