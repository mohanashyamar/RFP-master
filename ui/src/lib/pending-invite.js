const PENDING_INVITE_KEY = 'rag_studio_pending_invite_token'

export const savePendingInviteToken = (token) => {
  const cleaned = String(token || '').trim()
  if (!cleaned) return
  try {
    window.sessionStorage.setItem(PENDING_INVITE_KEY, cleaned)
  } catch {
    // Ignore storage errors in restricted browsing modes.
  }
}

export const getPendingInviteToken = () => {
  try {
    return (window.sessionStorage.getItem(PENDING_INVITE_KEY) || '').trim()
  } catch {
    return ''
  }
}

export const clearPendingInviteToken = () => {
  try {
    window.sessionStorage.removeItem(PENDING_INVITE_KEY)
  } catch {
    // Ignore storage errors.
  }
}

export const buildInviteAcceptPath = (token) => {
  const cleaned = String(token || '').trim()
  if (!cleaned) return '/invite/accept'
  return `/invite/accept#token=${encodeURIComponent(cleaned)}`
}

export const buildLoginWithInviteHref = ({ token, orgId = '', email = '' }) => {
  const params = new URLSearchParams()
  const cleanedToken = String(token || '').trim()
  const cleanedOrg = String(orgId || '').trim()
  const cleanedEmail = String(email || '').trim()
  if (cleanedToken) params.set('invite', cleanedToken)
  if (cleanedOrg) params.set('org', cleanedOrg)
  if (cleanedEmail) params.set('email', cleanedEmail)
  const qs = params.toString()
  return qs ? `/login?${qs}` : '/login'
}

export const buildSignUpWithInviteHref = (token) => {
  const cleaned = String(token || '').trim()
  return cleaned ? `/signup?invite=${encodeURIComponent(cleaned)}` : '/signup'
}
