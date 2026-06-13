/** Customer workspace sign-in links (vendor → tenant handoff). */

export const buildWorkspaceSignInUrl = (orgId, origin = '') => {
  const resolvedOrigin = origin
    || (typeof globalThis === 'undefined' ? '' : globalThis.location?.origin || '')
  const base = String(resolvedOrigin).replace(/\/$/, '')
  const slug = String(orgId || '').trim()
  if (!slug) return `${base}/login`
  return `${base}/login?org=${encodeURIComponent(slug)}`
}

export const readWorkspaceOrgHint = (searchParams) => {
  if (!searchParams) return ''
  return String(searchParams.get('org') || '').trim()
}
