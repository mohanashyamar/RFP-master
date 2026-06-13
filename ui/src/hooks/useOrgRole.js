import { useMemo } from 'react'
import { useAuth } from '../context/AuthContext'

const ORG_ADMIN = 'org_admin'
const MEMBER = 'member'

const resolveOrgRole = (orgId, { isPlatformAdmin, orgMemberships, orgGrants }) => {
  if (!orgId) return null
  if (isPlatformAdmin) return ORG_ADMIN
  const membership = orgMemberships.find((item) => item.org_id === orgId)
  if (membership?.role) return membership.role
  if (orgGrants.includes(orgId)) return MEMBER
  return null
}

export const useOrgRole = (orgId) => {
  const { isPlatformAdmin, orgGrants, orgMemberships } = useAuth()
  return useMemo(() => {
    const role = resolveOrgRole(orgId, { isPlatformAdmin, orgMemberships, orgGrants })
    const hasAccess = Boolean(role)
    const isOrgAdmin = isPlatformAdmin || role === ORG_ADMIN
    return {
      role,
      hasAccess,
      canRead: hasAccess,
      canWrite: hasAccess,
      canManageStructure: isOrgAdmin,
      canManageMembers: isOrgAdmin,
    }
  }, [orgId, isPlatformAdmin, orgGrants, orgMemberships])
}
