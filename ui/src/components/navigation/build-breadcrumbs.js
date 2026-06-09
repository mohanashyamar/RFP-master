import { LIBRARY_TABS, NAV } from '../../studio/copy'
import { buildTenantRoutes, parseRouteOrgId, VENDOR_ROUTES } from './nav-routes'

function buildAdminCrumbs(pathname) {
  const crumbs = [{ label: 'Admin', to: VENDOR_ROUTES.home }]
  if (pathname === '/admin' || pathname === '/admin/') {
    return crumbs
  }
  if (pathname.startsWith('/admin/models')) {
    crumbs.push({ label: NAV.modelCatalog })
    return crumbs
  }
  if (pathname.startsWith('/admin/platform')) {
    crumbs.push({ label: NAV.platformSettings })
    return crumbs
  }
  if (pathname.startsWith('/admin/audit')) {
    crumbs.push({ label: NAV.auditLog })
    return crumbs
  }
  return crumbs
}

function buildOrganizationCrumbs(pathname, orgName, routes) {
  const crumbs = [{ label: NAV.organization, to: routes.organizationStructure }]
  if (pathname.includes('/infrastructure')) {
    crumbs.push({ label: NAV.orgInfrastructure })
  } else if (pathname.includes('/structure')) {
    crumbs.push({ label: NAV.orgStructure })
  }
  if (orgName) {
    crumbs.push({ label: orgName })
  }
  return crumbs
}

function buildLibraryCrumbs(pathname, libraryName, routes) {
  const crumbs = [{ label: NAV.libraries, to: routes.libraries }]
  const projectId = pathname.match(/\/libraries\/([^/]+)/)?.[1]
  if (!projectId) {
    return crumbs
  }
  const label = libraryName || decodeURIComponent(projectId)
  crumbs.push({
    label,
    to: routes.libraryDocuments(decodeURIComponent(projectId)),
  })
  const tab = LIBRARY_TABS.find((entry) => pathname.includes(`/${entry.path}`))
  if (tab) {
    crumbs.push({ label: tab.label })
  }
  return crumbs
}

/**
 * @param {object} opts
 * @param {string} opts.pathname
 * @param {string} [opts.orgName]
 * @param {string} [opts.libraryName]
 */
export const buildBreadcrumbs = ({ pathname, orgName, libraryName }) => {
  const orgId = parseRouteOrgId(pathname)
  const routes = buildTenantRoutes(orgId)

  if (pathname.startsWith('/admin')) {
    return buildAdminCrumbs(pathname)
  }

  if (pathname.includes('/organization')) {
    return buildOrganizationCrumbs(pathname, orgName, routes)
  }

  if (pathname.includes('/libraries')) {
    return buildLibraryCrumbs(pathname, libraryName, routes)
  }

  if (pathname.includes('/home')) {
    return [{ label: NAV.home, to: routes.home }]
  }
  if (pathname.includes('/connection')) {
    return [{ label: NAV.connection, to: routes.connection }]
  }

  if (pathname.includes('/query')) {
    return [{ label: NAV.search }]
  }
  if (pathname.includes('/documents')) {
    return [{ label: NAV.documents, to: routes.documents }]
  }

  if (pathname.startsWith('/onboarding')) {
    return [{ label: 'Guided setup', to: VENDOR_ROUTES.onboarding }]
  }

  return [{ label: NAV.home, to: routes.home }]
}
