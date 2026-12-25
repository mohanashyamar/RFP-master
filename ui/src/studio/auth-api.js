import { resolveApiUrl } from '../lib/api-base-url'
import { buildAuthHeaders } from '../lib/api-headers'
import { clearAuthSession, setAuthTokens } from '../lib/auth-session'
import { parseApiDetail } from './api-errors'

export class AuthApiError extends Error {
  constructor(message, code = '', status = 0, extra = {}) {
    super(message)
    this.name = 'AuthApiError'
    this.code = code
    this.status = status
    this.extra = extra
  }
}

const parseAuthError = async (res) => {
  const retryHeader = res.headers?.get?.('Retry-After')
  const retryAfterHeader = retryHeader ? Number.parseInt(retryHeader, 10) : Number.NaN
  const headerExtra = Number.isFinite(retryAfterHeader) && retryAfterHeader > 0
    ? { retry_after_seconds: retryAfterHeader }
    : {}
  const bodyText = await res.text()
  if (!bodyText) return new AuthApiError(res.statusText || 'Request failed', '', res.status, headerExtra)
  try {
    const err = JSON.parse(bodyText)
    const detail = err.detail
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      return new AuthApiError(
        parseApiDetail(detail.detail || detail),
        String(detail.code || ''),
        res.status,
        { ...headerExtra, ...detail },
      )
    }
    return new AuthApiError(parseApiDetail(detail), '', res.status, headerExtra)
  } catch {
    return new AuthApiError(bodyText.slice(0, 500), '', res.status, headerExtra)
  }
}

export const authFetchJson = async (path, options = {}) => {
  const res = await fetch(resolveApiUrl(path), {
    ...options,
    credentials: 'include',
    headers: buildAuthHeaders({
      'X-Requested-With': 'XMLHttpRequest',
      ...(options.headers || {}),
    }),
  })
  if (!res.ok) {
    throw await parseAuthError(res)
  }
  if (res.status === 204) return null
  return res.json()
}

export const fetchTrialStatus = () => authFetchJson('/api/auth/trial')

export const fetchSocialProviders = () => authFetchJson('/api/auth/social/providers')

export const startTrial = async () => {
  const data = await authFetchJson('/api/auth/trial', {
    method: 'POST',
    body: JSON.stringify({}),
  })
  setAuthTokens(data)
  return data
}

export const login = async (email, password, mfaCode = '', { persist } = {}) => {
  const body = { email, password }
  if (mfaCode) body.mfa_code = mfaCode
  const data = await authFetchJson('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  setAuthTokens({ ...data, persist })
  return data
}

export const loginVendor = async (username, password, mfaCode = '') => {
  const body = { username, password }
  if (mfaCode) body.mfa_code = mfaCode
  const data = await authFetchJson('/api/auth/login/vendor', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  setAuthTokens(data)
  return data
}

export const loginOrg = async (username, orgId, password, mfaCode = '') => {
  const body = { username, org_id: orgId, password }
  if (mfaCode) body.mfa_code = mfaCode
  const data = await authFetchJson('/api/auth/login/org', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  setAuthTokens(data)
  return data
}

export const changePassword = async (currentPassword, newPassword) => {
  const data = await authFetchJson('/api/auth/change-password', {
    method: 'POST',
    body: JSON.stringify({
      current_password: currentPassword,
      new_password: newPassword,
    }),
  })
  setAuthTokens(data)
  return data
}

let refreshSessionInFlight = null

export const refreshSession = async () => {
  if (refreshSessionInFlight) {
    return refreshSessionInFlight
  }
  refreshSessionInFlight = (async () => {
    const data = await authFetchJson('/api/auth/refresh', {
      method: 'POST',
      body: JSON.stringify({}),
    })
    setAuthTokens(data)
    return data
  })().finally(() => {
    refreshSessionInFlight = null
  })
  return refreshSessionInFlight
}

export const logout = async () => {
  try {
    await authFetchJson('/api/auth/logout', {
      method: 'POST',
      body: JSON.stringify({}),
    })
  } finally {
    clearAuthSession()
  }
}

export const fetchMe = () => authFetchJson('/api/auth/me')

export const fetchMfaStatus = () => authFetchJson('/api/auth/mfa/status')

export const setupMfa = () =>
  authFetchJson('/api/auth/mfa/setup', {
    method: 'POST',
    body: JSON.stringify({}),
  })

export const confirmMfa = (code) =>
  authFetchJson('/api/auth/mfa/confirm', {
    method: 'POST',
    body: JSON.stringify({ code }),
  })

export const previewInvitation = (token) =>
  authFetchJson('/api/auth/invitations/preview', {
    method: 'POST',
    body: JSON.stringify({ token }),
  })

export const acceptInvitation = async (body) => {
  const data = await authFetchJson('/api/auth/invitations/accept', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (data?.access_token) {
    setAuthTokens(data)
  }
  return data
}

export const exchangeSocialToken = async (exchangeToken, mfaCode = '') => {
  const body = { exchange_token: exchangeToken }
  if (mfaCode) body.mfa_code = mfaCode
  const data = await authFetchJson('/api/auth/social/exchange', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  setAuthTokens(data)
  return data
}

export const exchangeSsoToken = async (exchangeToken, mfaCode = '') => {
  const body = { exchange_token: exchangeToken }
  if (mfaCode) body.mfa_code = mfaCode
  const data = await authFetchJson('/api/auth/sso/exchange', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  setAuthTokens(data)
  return data
}

export const fetchAuthPublicConfig = () => authFetchJson('/api/auth/public-config')

export const lookupAuthIdentifier = (email) =>
  authFetchJson('/api/auth/lookup', {
    method: 'POST',
    body: JSON.stringify({ email }),
  })

export const signUpAccount = async ({
  name,
  email,
  password,
  workspaceType = 'personal',
  companyName = '',
  workspaceName = '',
  inviteToken = '',
  acceptTerms = false,
  termsVersion = '',
  cfTurnstileToken = '',
}) => {
  const body = {
    name,
    email,
    password,
    workspace_type: workspaceType === 'team' ? 'team' : 'personal',
    accept_terms: Boolean(acceptTerms),
  }
  if (companyName && companyName.trim()) {
    body.company_name = companyName.trim()
  }
  if (workspaceName && workspaceName.trim()) {
    body.workspace_name = workspaceName.trim()
  }
  if (inviteToken && inviteToken.trim()) {
    body.invite_token = inviteToken.trim()
  }
  if (termsVersion && termsVersion.trim()) {
    body.terms_version = termsVersion.trim()
  }
  if (cfTurnstileToken && cfTurnstileToken.trim()) {
    body.cf_turnstile_token = cfTurnstileToken.trim()
  }
  const data = await authFetchJson('/api/auth/signup', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (data?.status === 'authenticated' && data?.access_token) {
    setAuthTokens(data)
  }
  return data
}

export const verifySignUpCode = async ({ email, code }) => {
  const data = await authFetchJson('/api/auth/signup/verify', {
    method: 'POST',
    body: JSON.stringify({ email, code }),
  })
  if (data?.status === 'authenticated' && data?.access_token) {
    setAuthTokens(data)
  }
  return data
}

export const resendSignUpCode = (email) =>
  authFetchJson('/api/auth/signup/resend', {
    method: 'POST',
    body: JSON.stringify({ email }),
  })

export const requestPasswordReset = (email, cfTurnstileToken = '') => {
  const body = { email }
  if (cfTurnstileToken && cfTurnstileToken.trim()) {
    body.cf_turnstile_token = cfTurnstileToken.trim()
  }
  return authFetchJson('/api/auth/forgot-password', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export const confirmPasswordReset = ({ email, code, newPassword }) =>
  authFetchJson('/api/auth/reset-password', {
    method: 'POST',
    body: JSON.stringify({ email, code, new_password: newPassword }),
  })

export const previewSocialLink = (token) =>
  authFetchJson('/api/auth/social/link/preview', {
    method: 'POST',
    body: JSON.stringify({ token }),
  })

export const confirmSocialLink = async ({ token, password, mfaCode = '' }) => {
  const body = { token, password }
  if (mfaCode && mfaCode.trim()) body.mfa_code = mfaCode.trim()
  const data = await authFetchJson('/api/auth/social/link/confirm', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (data?.access_token) {
    setAuthTokens(data)
  }
  return data
}

export const previewSocialEmailVerify = (token) =>
  authFetchJson('/api/auth/social/verify-email/preview', {
    method: 'POST',
    body: JSON.stringify({ token }),
  })

export const sendSocialEmailOtp = ({ token, email }) =>
  authFetchJson('/api/auth/social/verify-email/send', {
    method: 'POST',
    body: JSON.stringify({ token, email }),
  })

export const confirmSocialEmailOtp = ({ token, email, code }) =>
  authFetchJson('/api/auth/social/verify-email/confirm', {
    method: 'POST',
    body: JSON.stringify({ token, email, code }),
  })

export const fetchLinkedSocialProviders = () => authFetchJson('/api/auth/social/links')

export const unlinkSocialProvider = (provider) =>
  authFetchJson(`/api/auth/social/links/${encodeURIComponent(provider)}`, {
    method: 'DELETE',
  })

export const createFirstWorkspace = async ({ workspaceType = 'personal', workspaceName = '', companyName = '' }) => {
  const body = { workspace_type: workspaceType === 'team' ? 'team' : 'personal' }
  if (workspaceName && workspaceName.trim()) body.workspace_name = workspaceName.trim()
  if (companyName && companyName.trim()) body.company_name = companyName.trim()
  const data = await authFetchJson('/api/auth/workspaces/create', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (data?.access_token) {
    setAuthTokens(data)
  }
  return data
}
export const disableMfa = ({ currentPassword = '', mfaCode = '' }) =>
  authFetchJson('/api/auth/mfa/disable', {
    method: 'POST',
    body: JSON.stringify({
      current_password: currentPassword,
      mfa_code: mfaCode,
    }),
  })

export const regenerateMfaRecoveryCodes = () =>
  authFetchJson('/api/auth/mfa/recovery-codes/regenerate', {
    method: 'POST',
    body: JSON.stringify({}),
  })

export const fetchActiveSessions = () => authFetchJson('/api/auth/sessions')

export const revokeActiveSession = (sessionId) =>
  authFetchJson(`/api/auth/sessions/${encodeURIComponent(sessionId)}`, {
    method: 'DELETE',
  })

export const logoutAllDevices = async () => {
  try {
    return await authFetchJson('/api/auth/logout-all', {
      method: 'POST',
      body: JSON.stringify({}),
    })
  } finally {
    clearAuthSession()
  }
}

export const resendEmailVerification = () =>
  authFetchJson('/api/auth/email-verify/resend', {
    method: 'POST',
    body: JSON.stringify({}),
  })

export const confirmEmailVerification = (code) =>
  authFetchJson('/api/auth/email-verify/confirm', {
    method: 'POST',
    body: JSON.stringify({ code }),
  })

export const requestEmailChange = ({ newEmail, currentPassword = '' }) =>
  authFetchJson('/api/auth/email-change/request', {
    method: 'POST',
    body: JSON.stringify({
      new_email: newEmail,
      current_password: currentPassword,
    }),
  })

export const confirmEmailChange = async ({ newEmail, code }) => {
  const data = await authFetchJson('/api/auth/email-change/confirm', {
    method: 'POST',
    body: JSON.stringify({ new_email: newEmail, code }),
  })
  if (data?.access_token) {
    setAuthTokens(data)
  }
  return data
}
