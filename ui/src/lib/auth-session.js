/** In-memory access token only; refresh tokens live exclusively in HttpOnly cookies. */

import { clearOrgContext } from './active-org-id'

const LEGACY_REFRESH_TOKEN_KEY = 'rag-studio:refresh-token'
const SESSION_HINT_KEY = 'rag-studio:session-active'
const PERSIST_PREF_KEY = 'rag-studio:persist-session'

let accessToken = ''
let expiresAtMs = 0

export const purgeLegacyRefreshTokens = () => {
  if (globalThis.sessionStorage !== undefined) {
    globalThis.sessionStorage.removeItem(LEGACY_REFRESH_TOKEN_KEY)
  }
  if (globalThis.localStorage !== undefined) {
    globalThis.localStorage.removeItem(LEGACY_REFRESH_TOKEN_KEY)
  }
}

// Immediately scrub any legacy XSS-readable refresh token on module load.
purgeLegacyRefreshTokens()

export const getPersistSession = () => {
  if (globalThis.localStorage === undefined) return false
  return globalThis.localStorage.getItem(PERSIST_PREF_KEY) === '1'
}

export const setPersistSession = (persist) => {
  if (globalThis.localStorage === undefined) return
  if (persist) {
    globalThis.localStorage.setItem(PERSIST_PREF_KEY, '1')
  } else {
    globalThis.localStorage.removeItem(PERSIST_PREF_KEY)
  }
}

export const getAccessToken = () => accessToken

/** Refresh tokens are stored in HttpOnly cookies and never exposed to JavaScript storage. */
export const getRefreshToken = () => ''

const hasSessionHint = () => {
  if (globalThis.sessionStorage !== undefined && globalThis.sessionStorage.getItem(SESSION_HINT_KEY) === '1') {
    return true
  }
  if (globalThis.localStorage !== undefined && globalThis.localStorage.getItem(PERSIST_PREF_KEY) === '1') {
    return true
  }
  return false
}

export const setAuthTokens = ({
  access_token: nextAccess,
  expires_in: expiresIn,
  persist,
}) => {
  purgeLegacyRefreshTokens()
  accessToken = nextAccess || ''
  const ttlMs = Number(expiresIn || 0) * 1000
  expiresAtMs = ttlMs > 0 ? Date.now() + ttlMs : 0
  if (typeof persist === 'boolean') {
    setPersistSession(persist)
  }
  if (accessToken && globalThis.sessionStorage !== undefined) {
    globalThis.sessionStorage.setItem(SESSION_HINT_KEY, '1')
  }
}

export const clearAuthSession = () => {
  accessToken = ''
  expiresAtMs = 0
  clearOrgContext()
  purgeLegacyRefreshTokens()
  if (globalThis.sessionStorage !== undefined) {
    globalThis.sessionStorage.removeItem(SESSION_HINT_KEY)
  }
  if (globalThis.localStorage !== undefined) {
    globalThis.localStorage.removeItem(PERSIST_PREF_KEY)
  }
}

export const hasAuthSession = () => Boolean(getAccessToken() || hasSessionHint())

export const isAccessTokenExpired = () => {
  if (!accessToken) return true
  if (!expiresAtMs) return false
  return Date.now() >= expiresAtMs - 30_000
}
