import { useLocation } from 'react-router-dom'
import { useOrg } from '../../context/OrgContext'

/** Shown in tenant workspace when vendor opened an org from admin (until per-org login exists). */
export const TenantSupportBanner = () => {
  const { pathname } = useLocation()
  const { organizations, activeOrgId } = useOrg()
  if (!pathname.startsWith('/app')) return null
  const activeOrg = organizations.find((o) => o.id === activeOrgId)
  if (!activeOrg) return null
  return (
    <output
      className="mb-4 block rounded-lg border border-indigo-200 bg-indigo-50 px-4 py-2 text-sm text-indigo-900"
    >
      Workspace: <strong>{activeOrg.display_name}</strong>
    </output>
  )
}
