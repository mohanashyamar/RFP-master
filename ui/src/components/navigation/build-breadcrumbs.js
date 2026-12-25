import { LIBRARY_TABS, NAV } from '../../studio/copy'
import { buildTenantRoutes, parseRouteOrgId, VENDOR_ROUTES } from './nav-routes'

function buildAdminCrumbs(pathname) {
  const crumbs = [{ label: 'Platform', to: VENDOR_ROUTES.home }]
  if (pathname === '/admin' || pathname === '/admin/') {
    crumbs.push({ label: NAV.vendorHome })
    return crumbs
  }
  if (pathname.startsWith('/admin/models')) {
    crumbs.push({ label: NAV.modelCatalog })
    return crumbs
  }
  if (pathname.startsWith('/admin/vector-db')) {
    crumbs.push({ label: NAV.vectorDbCatalog })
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
  if (pathname.startsWith('/admin/logs')) {
    crumbs.push({ label: NAV.logs })
    return crumbs
  }
  return crumbs
}

function buildOrganizationCrumbs(pathname, routes) {
  const crumbs = [{ label: NAV.groupKnowledge }, { label: NAV.organization, to: routes.organizationStructure }]
  if (pathname.includes('/infrastructure')) {
    crumbs.push({ label: NAV.orgInfrastructure })
  } else if (pathname.includes('/structure')) {
    crumbs.push({ label: NAV.orgStructure })
  }
  return crumbs
}

function buildLibraryCrumbs(pathname, libraryName, routes) {
  const crumbs = [{ label: NAV.groupKnowledge }, { label: NAV.libraries, to: routes.libraries }]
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

function buildTenantAdminCrumbs(pathname, routes) {
  const crumbs = [{ label: NAV.groupAdmin }]
  if (pathname.includes('/admin/members')) crumbs.push({ label: NAV.membersRoles, to: routes.adminMembers })
  else if (pathname.includes('/admin/security')) crumbs.push({ label: NAV.securitySso, to: routes.adminSecurity })
  else if (pathname.includes('/admin/models')) crumbs.push({ label: NAV.modelsRetrieval, to: routes.adminModels })
  else if (pathname.includes('/admin/ingest')) crumbs.push({ label: NAV.ingestConnectors, to: routes.adminIngest })
  else if (pathname.includes('/admin/audit')) crumbs.push({ label: NAV.audit, to: routes.adminAudit })
  return crumbs
}

/**
 * @param {object} opts
 * @param {string} opts.pathname
 * @param {string} [opts.orgName]
 * @param {string} [opts.libraryName]
 */
export const buildBreadcrumbs = ({ pathname, libraryName }) => {
  const orgId = parseRouteOrgId(pathname)
  const routes = buildTenantRoutes(orgId)

  if (pathname.startsWith('/admin')) {
    return buildAdminCrumbs(pathname)
  }

  if (pathname.includes('/admin/')) {
    return buildTenantAdminCrumbs(pathname, routes)
  }

  if (pathname.includes('/organization')) {
    return buildOrganizationCrumbs(pathname, routes)
  }

  if (pathname.includes('/libraries')) {
    return buildLibraryCrumbs(pathname, libraryName, routes)
  }

  if (pathname.includes('/home')) {
    return [{ label: NAV.home, to: routes.home }]
  }
  if (pathname.includes('/connect') || pathname.includes('/connection')) {
    return [{ label: NAV.groupConnect }, { label: NAV.assistants, to: routes.connect }]
  }

  if (pathname.includes('/query') || pathname.includes('/ask')) {
    return [{ label: NAV.ask }]
  }
  if (pathname.includes('/documents')) {
    return [{ label: NAV.groupKnowledge }, { label: NAV.allDocuments, to: routes.documents }]
  }

  if (pathname.startsWith('/onboarding')) {
    return [{ label: NAV.guidedSetup, to: VENDOR_ROUTES.onboarding }]
  }

  return [{ label: NAV.home, to: routes.home }]
}
