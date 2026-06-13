/**
 * Resolve API paths for dev (relative /api) vs production (VITE_API_BASE_URL).
 */

export const resolveApiUrl = (path) => {
  const rawBase = import.meta.env.VITE_API_BASE_URL
  if (!rawBase || typeof rawBase !== 'string') {
    return path
  }
  if (/^https?:\/\//i.test(path)) {
    return path
  }
  const base = rawBase.replace(/\/$/, '')
  const suffix = path.startsWith('/') ? path : `/${path}`
  return `${base}${suffix}`
}
