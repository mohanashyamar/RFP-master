/** In-memory access token + sessionStorage refresh token. */

import { clearOrgContext } from './active-org-id'

const REFRESH_TOKEN_KEY = 'rag-studio:refresh-token'

let accessToken = ''
let expiresAtMs = 0

export const getAccessToken = () => accessToken

export const getRefreshToken = () => {
  if (globalThis.sessionStorage === undefined) return ''
  return globalThis.sessionStorage.getItem(REFRESH_TOKEN_KEY) || ''
}

export const setAuthTokens = ({ access_token: nextAccess, refresh_token: nextRefresh, expires_in: expiresIn }) => {
  accessToken = nextAccess || ''
  const ttlMs = Number(expiresIn || 0) * 1000
  expiresAtMs = ttlMs > 0 ? Date.now() + ttlMs : 0
  if (globalThis.sessionStorage !== undefined) {
    if (nextRefresh) {
      globalThis.sessionStorage.setItem(REFRESH_TOKEN_KEY, nextRefresh)
    }
  }
}

export const clearAuthSession = () => {
  accessToken = ''
  expiresAtMs = 0
  clearOrgContext()
  if (globalThis.sessionStorage !== undefined) {
    globalThis.sessionStorage.removeItem(REFRESH_TOKEN_KEY)
  }
}

export const hasAuthSession = () => Boolean(getAccessToken() || getRefreshToken())

export const isAccessTokenExpired = () => {
  if (!accessToken) return true
  if (!expiresAtMs) return false
  return Date.now() >= expiresAtMs - 30_000
}
