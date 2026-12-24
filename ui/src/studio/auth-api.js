import { resolveApiUrl } from '../lib/api-base-url'
import { buildAuthHeaders } from '../lib/api-headers'
import { clearAuthSession, getRefreshToken, setAuthTokens } from '../lib/auth-session'
import { parseApiDetail } from './api-errors'

export class AuthApiError extends Error {
  constructor(message, code = '', status = 0) {
    super(message)
    this.name = 'AuthApiError'
    this.code = code
    this.status = status
  }
}

const parseAuthError = async (res) => {
  const bodyText = await res.text()
  if (!bodyText) return new AuthApiError(res.statusText || 'Request failed', '', res.status)
  try {
    const err = JSON.parse(bodyText)
    const detail = err.detail
    if (detail && typeof detail === 'object' && !Array.isArray(detail)) {
      return new AuthApiError(
        parseApiDetail(detail.detail || detail),
        String(detail.code || ''),
        res.status,
      )
    }
    return new AuthApiError(parseApiDetail(detail), '', res.status)
  } catch {
    return new AuthApiError(bodyText.slice(0, 500), '', res.status)
  }
}

const authFetchJson = async (path, options = {}) => {
  const res = await fetch(resolveApiUrl(path), {
    ...options,
    headers: buildAuthHeaders(options.headers || {}),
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

export const login = async (email, password, mfaCode = '') => {
  const body = { email, password }
  if (mfaCode) body.mfa_code = mfaCode
  const data = await authFetchJson('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  setAuthTokens(data)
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

export const refreshSession = async () => {
  const refreshToken = getRefreshToken()
  if (!refreshToken) {
    throw new Error('No refresh token available.')
  }
  const data = await authFetchJson('/api/auth/refresh', {
    method: 'POST',
    body: JSON.stringify({ refresh_token: refreshToken }),
  })
  setAuthTokens(data)
  return data
}

export const logout = async () => {
  const refreshToken = getRefreshToken()
  try {
    if (refreshToken) {
      await authFetchJson('/api/auth/logout', {
        method: 'POST',
        body: JSON.stringify({ refresh_token: refreshToken }),
      })
    }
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

export const acceptInvitation = (body) =>
  authFetchJson('/api/auth/invitations/accept', {
    method: 'POST',
    body: JSON.stringify(body),
  })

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
