import PropTypes from 'prop-types'
import { Navigate, Outlet } from 'react-router-dom'
import { useOrg } from '../../context/OrgContext'
import { useOrgRole } from '../../hooks/useOrgRole'
import { useTenantRoutes } from '../../hooks/useTenantRoutes'

/** Hide org admin routes from members. Server routes still enforce the same roles. */
export const RequireOrgAdmin = ({ permission = 'admin' }) => {
  const { activeOrgId, isLoading } = useOrg()
  const routes = useTenantRoutes()
  const role = useOrgRole(activeOrgId)

  const allowed = (() => {
    if (permission === 'members') return role.canManageMembers
    if (permission === 'settings') return role.canManageSettings
    if (permission === 'ingest') return role.canManageIngest
    if (permission === 'structure') return role.canManageStructure
    return role.isOrgAdmin || role.canManageMembers || role.canManageSettings || role.canManageIngest
  })()

  if (isLoading) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center text-sm text-slate-600">
        Checking access…
      </div>
    )
  }

  if (!allowed) {
    return <Navigate to={routes.home} replace />
  }

  return <Outlet />
}

RequireOrgAdmin.propTypes = {
  permission: PropTypes.oneOf(['admin', 'members', 'settings', 'ingest', 'structure']),
}
