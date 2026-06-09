/** Route paths and layout helpers for product navigation. */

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
    organization: `${base}/organization`,
    organizationStructure: `${base}/organization/structure`,
    organizationInfrastructure: `${base}/organization/infrastructure`,
    libraries: `${base}/libraries`,
    documents: `${base}/documents`,
    search: `${base}/query`,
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
  platform: '/admin/platform',
  audit: '/admin/audit',
  onboarding: '/onboarding',
}

/** @deprecated Legacy path aliases — use VENDOR_ROUTES or buildTenantRoutes */
export const ROUTES = {
  home: VENDOR_ROUTES.home,
  organization: TENANT_ROUTES.organization,
  organizationStructure: TENANT_ROUTES.organizationStructure,
  organizationInfrastructure: TENANT_ROUTES.organizationInfrastructure,
  builderLegacy: '/builder',
  libraries: TENANT_ROUTES.libraries,
  search: TENANT_ROUTES.search,
  settings: VENDOR_ROUTES.platform,
  onboarding: VENDOR_ROUTES.onboarding,
}

export const WIDE_LAYOUT_PREFIXES = [
  '/organization',
  '/builder',
  '/app/organization',
  '/app/orgs/',
  '/libraries/',
  '/app/libraries/',
]

export const isWideLayoutPath = (pathname) =>
  WIDE_LAYOUT_PREFIXES.some((prefix) => {
    if (prefix.endsWith('/')) {
      return pathname.startsWith(prefix) && pathname.length > prefix.length
    }
    return pathname === prefix || pathname.startsWith(`${prefix}/`)
  })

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
  const routes = buildTenantRoutes(orgId)
  if (pathname.match(/^\/app\/orgs\/[^/]+\/home/)) return routes.home
  if (pathname.includes('/connection')) return routes.connection
  if (pathname.includes('/organization/infrastructure')) return routes.organizationInfrastructure
  if (pathname.includes('/organization')) return routes.organizationStructure + search
  if (pathname.includes('/libraries/')) {
    const projectId = parseLibraryProjectId(pathname)
    const tab = libraryTabFromPath(pathname)
    return projectId ? routes.libraryTab(projectId, tab) : routes.libraries
  }
  if (pathname.includes('/documents')) return routes.documents + search
  if (pathname.includes('/query')) return routes.search + search
  return routes.home
}
