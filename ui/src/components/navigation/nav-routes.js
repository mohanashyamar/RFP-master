/** Route paths and layout helpers for product navigation. */

import { sanitizeInternalPath } from '../../lib/safe-internal-path'

export const ORG_ROUTE_PREFIX = '/app/orgs'

const enc = (value) => encodeURIComponent(value)

export const parseRouteOrgId = (pathname) => {
  const match = pathname.match(/^\/app\/orgs\/([^/]+)/)
  return match?.[1] ? decodeURIComponent(match[1]) : ''
}

/** Build tenant paths scoped to an organization. */
export const buildTenantRoutes = (orgId) => {
  const base = orgId ? `${ORG_ROUTE_PREFIX}/${enc(orgId)}` : '/app'
  return {
    home: `${base}/home`,
    connection: `${base}/connection`,
    connect: `${base}/connect`,
    organization: `${base}/organization`,
    organizationStructure: `${base}/organization/structure`,
    organizationInfrastructure: `${base}/organization/infrastructure`,
    libraries: `${base}/libraries`,
    documents: `${base}/documents`,
    search: `${base}/query`,
    evaluations: `${base}/evaluations`,
    connectors: `${base}/connectors`,
    ask: `${base}/ask`,
    adminMembers: `${base}/admin/members`,
    adminSecurity: `${base}/admin/security`,
    adminModels: `${base}/admin/models`,
    adminIngest: `${base}/admin/ingest`,
    adminAudit: `${base}/admin/audit`,
    libraryTab: (projectId, tab = 'documents') =>
      `${base}/libraries/${enc(projectId)}/${tab}`,
    libraryDocuments: (projectId) => `${base}/libraries/${enc(projectId)}/documents`,
    libraryDesign: (projectId) => `${base}/libraries/${enc(projectId)}/design`,
    libraryConnect: (projectId) => `${base}/libraries/${enc(projectId)}/connect`,
    documentsWithProject: (projectId) =>
      `${base}/documents?filter_project_id=${enc(projectId)}`,
    queryWithNode: (nodeId) =>
      nodeId ? `${base}/query?node=${enc(nodeId)}` : `${base}/query`,
    structureWithNode: (nodeId) =>
      nodeId
        ? `${base}/organization/structure?node=${enc(nodeId)}`
        : `${base}/organization/structure`,
  }
}

/** @deprecated Use buildTenantRoutes(orgId) — kept for gradual migration */
export const TENANT_ROUTES = buildTenantRoutes('')

export const VENDOR_ROUTES = {
  home: '/admin',
  models: '/admin/models',
  vectorDb: '/admin/vector-db',
  platform: '/admin/platform',
  audit: '/admin/audit',
  logs: '/admin/logs',
  onboarding: '/onboarding',
}

const legacyTenantRoutes = buildTenantRoutes('')

/** @deprecated Legacy path aliases — use VENDOR_ROUTES or buildTenantRoutes */
export const ROUTES = {
  home: VENDOR_ROUTES.home,
  organization: legacyTenantRoutes.organization,
  organizationStructure: legacyTenantRoutes.organizationStructure,
  organizationInfrastructure: legacyTenantRoutes.organizationInfrastructure,
  builderLegacy: '/builder',
  libraries: legacyTenantRoutes.libraries,
  search: legacyTenantRoutes.search,
  settings: VENDOR_ROUTES.platform,
  onboarding: VENDOR_ROUTES.onboarding,
}

export const isCanvasLayoutPath = (pathname) =>
  pathname.includes('/organization/structure') || pathname.includes('/organization/infrastructure')

export const isWideLayoutPath = (pathname) =>
  isCanvasLayoutPath(pathname) || pathname.includes('/documents')

export const libraryTabFromPath = (pathname) => {
  const match = pathname.match(/\/libraries\/[^/]+\/(documents|design|connect)/)
  return match?.[1] || 'documents'
}

export const parseLibraryProjectId = (pathname) => {
  const match = pathname.match(/\/(?:app\/(?:orgs\/[^/]+\/)?)?libraries\/([^/]+)/)
  return match?.[1] ? decodeURIComponent(match[1]) : ''
}

export const parseStructureNodeId = (search) => {
  const params = new URLSearchParams(search.startsWith('?') ? search.slice(1) : search)
  const node = params.get('node') || ''
  return node.trim()
}

export const remapTenantPathToOrg = (pathname, search, orgId) => {
  const safePathname = sanitizeInternalPath(pathname, `${ORG_ROUTE_PREFIX}/default/home`)
  const routes = buildTenantRoutes(orgId)
  const fallback = routes.home
  if (/^\/app\/orgs\/[^/]+\/home/.exec(safePathname)) return fallback
  if (safePathname.includes('/connection') || safePathname.includes('/connect')) return routes.connect
  if (safePathname.includes('/admin/members')) return routes.adminMembers
  if (safePathname.includes('/admin/security')) return routes.adminSecurity
  if (safePathname.includes('/admin/models')) return routes.adminModels
  if (safePathname.includes('/admin/ingest')) return routes.adminIngest
  if (safePathname.includes('/admin/audit')) return routes.adminAudit
  if (safePathname.includes('/organization/infrastructure')) return routes.organizationInfrastructure
  if (safePathname.includes('/organization')) {
    return sanitizeInternalPath(routes.organizationStructure + search, fallback)
  }
  if (safePathname.includes('/libraries/')) {
    const projectId = parseLibraryProjectId(safePathname)
    const tab = libraryTabFromPath(safePathname)
    return sanitizeInternalPath(
      projectId ? routes.libraryTab(projectId, tab) : routes.libraries,
      fallback,
    )
  }
  if (safePathname.includes('/documents')) {
    return sanitizeInternalPath(routes.documents + search, fallback)
  }
  if (safePathname.includes('/query') || safePathname.includes('/ask')) {
    return sanitizeInternalPath(routes.search + search, fallback)
  }
  return fallback
}
