import { resolveApiUrl } from '../lib/api-base-url'
import { buildAuthHeaders } from '../lib/api-headers'
import { clearAuthSession, getRefreshToken, setAuthTokens } from '../lib/auth-session'
import { parseApiDetail } from './api-errors'

const parseAuthError = async (res) => {
  const bodyText = await res.text()
  if (!bodyText) return res.statusText || 'Request failed'
  try {
    const err = JSON.parse(bodyText)
    return parseApiDetail(err.detail)
  } catch {
    return bodyText.slice(0, 500)
  }
}

const authFetchJson = async (path, options = {}) => {
  const res = await fetch(resolveApiUrl(path), {
    ...options,
    headers: buildAuthHeaders(options.headers || {}),
  })
  if (!res.ok) {
    throw new Error(await parseAuthError(res))
  }
  if (res.status === 204) return null
  return res.json()
}

export const login = async (email, password) => {
  const data = await authFetchJson('/api/auth/login', {
    method: 'POST',
    body: JSON.stringify({ email, password }),
  })
  setAuthTokens(data)
  return data
}

export const loginVendor = async (username, password) => {
  const data = await authFetchJson('/api/auth/login/vendor', {
    method: 'POST',
    body: JSON.stringify({ username, password }),
  })
  setAuthTokens(data)
  return data
}

export const loginOrg = async (username, orgId, password) => {
  const data = await authFetchJson('/api/auth/login/org', {
    method: 'POST',
    body: JSON.stringify({ username, org_id: orgId, password }),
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
