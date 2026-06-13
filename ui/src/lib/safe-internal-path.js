/** Reject external or protocol-relative targets before React Router navigation. */

const PROTOCOL_PATTERN = /^[a-zA-Z][a-zA-Z0-9+.-]*:/

/**
 * @param {unknown} path
 * @returns {path is string}
 */
export const isSafeInternalPath = (path) => {
  if (typeof path !== 'string') return false
  const trimmed = path.trim()
  if (!trimmed.startsWith('/') || trimmed.startsWith('//')) return false
  if (PROTOCOL_PATTERN.test(trimmed)) return false
  if (trimmed.includes('\\')) return false
  return true
}

/**
 * @param {unknown} path
 * @returns {string | null}
 */
export const pathFromRedirectSource = (path) => {
  if (typeof path === 'string') return path.trim()
  if (path && typeof path === 'object' && typeof path.pathname === 'string') {
    const pathname = path.pathname.trim()
    const search = typeof path.search === 'string' ? path.search : ''
    return `${pathname}${search}`
  }
  return null
}

/**
 * @param {unknown} path
 * @param {string} fallback
 * @returns {string}
 */
export const sanitizeInternalPath = (path, fallback) => {
  const candidate = pathFromRedirectSource(path) ?? path
  return isSafeInternalPath(candidate) ? String(candidate).trim() : fallback
}
