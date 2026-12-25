import PropTypes from 'prop-types'
import { Navigate, useLocation } from 'react-router-dom'
import { buildTenantRoutes, libraryTabFromPath, parseLibraryProjectId } from '../components/navigation/nav-routes'
import { useOrg } from '../context/OrgContext'
import { getActiveOrgId } from '../lib/active-org-id'

const resolveOrgId = (organizations) => {
  const cached = getActiveOrgId()
  if (cached && organizations.some((org) => org.id === cached)) {
    return cached
  }
  return organizations[0]?.id || ''
}

/** Redirect legacy /app/* paths to /app/orgs/:orgId/* */
export const LegacyTenantRedirect = ({ target }) => {
  const { pathname, search } = useLocation()
  const { organizations, isLoading } = useOrg()

  if (isLoading) {
    return <p className="text-sm text-slate-500">Loading organization…</p>
  }

  const orgId = resolveOrgId(organizations)
  if (!orgId) {
    return <Navigate to="/login/select-org" replace />
  }

  const routes = buildTenantRoutes(orgId)

  if (target === 'home') return <Navigate to={routes.home} replace />
  if (target === 'connection' || target === 'connect') return <Navigate to={routes.connect} replace />
  if (target === 'ask') return <Navigate to={routes.search + search} replace />
  if (target === 'documents') return <Navigate to={routes.documents + search} replace />
  if (target === 'query') return <Navigate to={routes.search + search} replace />
  if (target === 'libraries') return <Navigate to={routes.libraries} replace />
  if (target === 'organization-structure') {
    return <Navigate to={routes.organizationStructure + search} replace />
  }
  if (target === 'organization-infrastructure') {
    return <Navigate to={routes.organizationInfrastructure} replace />
  }
  if (target === 'library') {
    const projectId = parseLibraryProjectId(pathname)
    if (!projectId) return <Navigate to={routes.libraries} replace />
    const tab = libraryTabFromPath(pathname)
    return <Navigate to={routes.libraryTab(projectId, tab)} replace />
  }

  return <Navigate to={routes.home} replace />
}

LegacyTenantRedirect.propTypes = {
  target: PropTypes.string.isRequired,
}
