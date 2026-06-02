import { LIBRARY_TABS, NAV } from '../../studio/copy'
import { TENANT_ROUTES, VENDOR_ROUTES } from './nav-routes'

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

function buildOrganizationCrumbs(pathname, orgName) {
  const crumbs = [{ label: NAV.organization, to: TENANT_ROUTES.organizationStructure }]
  if (pathname.includes('/infrastructure')) {
    crumbs.push({ label: NAV.orgInfrastructure })
  } else if (pathname.includes('/structure') || pathname === '/builder') {
    crumbs.push({ label: NAV.orgStructure })
  }
  if (orgName) {
    crumbs.push({ label: orgName })
  }
  return crumbs
}

function buildLibraryCrumbs(pathname, libraryName) {
  const libPrefix = pathname.startsWith('/app/libraries') ? '/app/libraries' : '/libraries'
  const crumbs = [{ label: NAV.libraries, to: TENANT_ROUTES.libraries }]
  const projectId = pathname.match(/\/libraries\/([^/]+)/)?.[1]
  if (!projectId) {
    return crumbs
  }
  const label = libraryName || decodeURIComponent(projectId)
  crumbs.push({
    label,
    to: `${libPrefix}/${projectId}/documents`,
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
  if (pathname.startsWith('/admin')) {
    return buildAdminCrumbs(pathname)
  }

  if (
    pathname.startsWith('/app/organization')
    || pathname.startsWith('/organization')
    || pathname.startsWith('/builder')
  ) {
    return buildOrganizationCrumbs(pathname, orgName)
  }

  const libPrefix = pathname.startsWith('/app/libraries') ? '/app/libraries' : '/libraries'
  if (pathname.startsWith(libPrefix)) {
    return buildLibraryCrumbs(pathname, libraryName)
  }

  if (pathname.startsWith('/app/home')) {
    return [{ label: NAV.home, to: TENANT_ROUTES.home }]
  }
  if (pathname.startsWith('/app/connection')) {
    return [{ label: NAV.connection, to: TENANT_ROUTES.connection }]
  }

  if (pathname.startsWith('/app/query') || pathname.startsWith('/query')) {
    return [{ label: NAV.search }]
  }
  if (pathname.startsWith('/app/documents')) {
    return [{ label: NAV.documents, to: TENANT_ROUTES.documents }]
  }

  if (pathname.startsWith('/onboarding')) {
    return [{ label: 'Guided setup', to: VENDOR_ROUTES.onboarding }]
  }

  if (pathname === '/dashboard') {
    return [{ label: NAV.vendorHome, to: VENDOR_ROUTES.home }]
  }

  return [{ label: NAV.home, to: TENANT_ROUTES.home }]
}
