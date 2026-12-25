import { useMemo } from 'react'
import { useAuth } from '../context/AuthContext'

const ORG_ADMIN = 'org_admin'
const MEMBER = 'member'

const resolveOrgMembership = (orgId, { isPlatformAdmin, orgMemberships, orgGrants }) => {
  if (!orgId) return null
  if (isPlatformAdmin) {
    return {
      role: ORG_ADMIN,
      permissions: [],
      can_manage_structure: true,
      can_manage_members: true,
      can_manage_settings: true,
      can_manage_ingest: true,
    }
  }
  const membership = orgMemberships.find((item) => item.org_id === orgId)
  if (membership) {
    return {
      role: membership.role,
      permissions: membership.permissions || [],
      can_manage_structure: Boolean(membership.can_manage_structure),
      can_manage_members: Boolean(membership.can_manage_members),
      can_manage_settings: Boolean(membership.can_manage_settings),
      can_manage_ingest: Boolean(membership.can_manage_ingest),
    }
  }
  if (orgGrants.includes(orgId)) {
    return {
      role: MEMBER,
      permissions: [],
      can_manage_structure: false,
      can_manage_members: false,
      can_manage_settings: false,
      can_manage_ingest: false,
    }
  }
  return null
}

export const useOrgRole = (orgId) => {
  const { isPlatformAdmin, orgGrants, orgMemberships, user } = useAuth()
  const isTrial = Boolean(user?.is_trial)
  return useMemo(() => {
    const membership = resolveOrgMembership(orgId, { isPlatformAdmin, orgMemberships, orgGrants })
    const role = membership?.role ?? null
    const hasAccess = Boolean(role)
    const canManageStructure = Boolean(membership?.can_manage_structure)
    const canManageMembers = Boolean(membership?.can_manage_members)
    const canManageSettings = Boolean(membership?.can_manage_settings)
    const canManageIngest = Boolean(membership?.can_manage_ingest)
    return {
      role,
      permissions: membership?.permissions ?? [],
      hasAccess,
      canRead: hasAccess,
      canWrite: hasAccess && !isTrial,
      canManageStructure,
      canManageMembers,
      canManageSettings,
      canManageIngest,
      isOrgAdmin: isPlatformAdmin || role === ORG_ADMIN,
    }
  }, [orgId, isPlatformAdmin, orgGrants, orgMemberships, isTrial])
}
