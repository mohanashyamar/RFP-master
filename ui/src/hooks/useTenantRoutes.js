import { useMemo } from 'react'
import { useParams } from 'react-router-dom'
import { buildTenantRoutes } from '../components/navigation/nav-routes'
import { useOrg } from '../context/OrgContext'

/** Org-scoped tenant paths from URL :orgId (falls back to activeOrgId). */
export const useTenantRoutes = () => {
  const { orgId: routeOrgId } = useParams()
  const { activeOrgId } = useOrg()
  const orgId = routeOrgId || activeOrgId || ''
  return useMemo(() => buildTenantRoutes(orgId), [orgId])
}
