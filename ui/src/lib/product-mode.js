/** Product UI mode — vendor admin vs tenant workspace vs dev inference chrome. */

export const showDevInference = import.meta.env.VITE_DEV_INFERENCE === 'true'

export const isVendorPath = (pathname) =>
  pathname === '/admin' || pathname.startsWith('/admin/')

export const isTenantPath = (pathname) =>
  pathname === '/app' || pathname.startsWith('/app/')

export const isLegacyProductPath = (pathname) =>
  pathname.startsWith('/dashboard')
  || pathname.startsWith('/organization')
  || pathname.startsWith('/builder')
  || pathname.startsWith('/libraries')
  || pathname.startsWith('/query')
  || pathname.startsWith('/settings')

export const getAppShell = (pathname) => {
  if (isVendorPath(pathname)) return 'vendor'
  if (isTenantPath(pathname)) return 'tenant'
  if (isLegacyProductPath(pathname)) return 'legacy'
  return 'other'
}
