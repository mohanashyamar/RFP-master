/** Route paths and layout helpers for product navigation. */

export const VENDOR_ROUTES = {
  home: '/admin',
  models: '/admin/models',
  platform: '/admin/platform',
  audit: '/admin/audit',
  onboarding: '/onboarding',
}

export const TENANT_ROUTES = {
  home: '/app/home',
  connection: '/app/connection',
  organization: '/app/organization',
  organizationStructure: '/app/organization/structure',
  organizationInfrastructure: '/app/organization/infrastructure',
  libraries: '/app/libraries',
  documents: '/app/documents',
  search: '/app/query',
}

/** @deprecated Legacy path aliases — use VENDOR_ROUTES or TENANT_ROUTES directly */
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
    || pathname.match(/\/app\/libraries\/[^/]+\/(documents|design|connect)/)
  return match?.[1] || 'documents'
}

export const parseLibraryProjectId = (pathname) => {
  const match = pathname.match(/\/(?:app\/)?libraries\/([^/]+)/)
  return match?.[1] ? decodeURIComponent(match[1]) : ''
}
