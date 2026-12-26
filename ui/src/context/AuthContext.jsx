import { toast } from 'sonner'
import PropTypes from 'prop-types'
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { clearOrgContext } from '../lib/active-org-id'
import { AUTH_SESSION_CLEARED_EVENT } from '../lib/api-client'
import { clearAuthSession, hasAuthSession } from '../lib/auth-session'
import {
  AuthApiError,
  changePassword as changePasswordApi,
  fetchMe,
  login as loginApi,
  loginOrg as loginOrgApi,
  loginVendor as loginVendorApi,
  logout as logoutApi,
  refreshSession,
  startTrial as startTrialApi,
} from '../studio/auth-api'
import { clearTrialSession, markTrialSession, rememberSessionEnd, isTrialSessionMarked } from '../lib/trial-session'

const AuthContext = createContext(null)

const credentialFailure = (err) =>
  err instanceof AuthApiError && (err.status === 401 || err.status === 403)

const wait = (ms) => new Promise((resolve) => {
  setTimeout(resolve, ms)
})

const dropStoredSession = () => {
  if (isTrialSessionMarked()) rememberSessionEnd('trial_expired')
  clearAuthSession()
  clearTrialSession()
}

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null)
  const [isLoading, setIsLoading] = useState(true)
  const [sessionHold, setSessionHold] = useState(false)

  const loadProfile = useCallback(async () => {
    const profile = await fetchMe()
    setUser(profile)
    setSessionHold(false)
    return profile
  }, [])

  const bootstrapSession = useCallback(async () => {
    if (!hasAuthSession()) {
      setSessionHold(false)
      setIsLoading(false)
      return
    }
    setIsLoading(true)
    for (let attempt = 0; attempt < 3; attempt += 1) {
      try {
        try {
          await refreshSession()
        } catch (err) {
          if (credentialFailure(err) || !(err instanceof AuthApiError)) throw err
        }
        await loadProfile()
        setIsLoading(false)
        return
      } catch (err) {
        if (credentialFailure(err) || !(err instanceof AuthApiError)) {
          dropStoredSession()
          setUser(null)
          setSessionHold(false)
          setIsLoading(false)
          return
        }
        if (attempt < 2) await wait(400 * (attempt + 1))
      }
    }
    setSessionHold(true)
    setIsLoading(false)
  }, [loadProfile])

  useEffect(() => {
    bootstrapSession()
  }, [bootstrapSession])

  const login = useCallback(async (email, password, mfaCode = '') => {
    await loginApi(email, password, mfaCode)
    clearTrialSession()
    return loadProfile()
  }, [loadProfile])

  const startTrial = useCallback(async () => {
    await startTrialApi()
    markTrialSession()
    return loadProfile()
  }, [loadProfile])

  const loginVendor = useCallback(async (username, password, mfaCode = '') => {
    await loginVendorApi(username, password, mfaCode)
    clearTrialSession()
    return loadProfile()
  }, [loadProfile])

  const loginOrg = useCallback(async (username, orgId, password, mfaCode = '') => {
    await loginOrgApi(username, orgId, password, mfaCode)
    clearTrialSession()
    return loadProfile()
  }, [loadProfile])

  const changePassword = useCallback(async (currentPassword, newPassword) => {
    await changePasswordApi(currentPassword, newPassword)
    return loadProfile()
  }, [loadProfile])

  useEffect(() => {
    const handleSessionCleared = () => {
      clearTrialSession()
      clearOrgContext()
      setSessionHold(false)
      setUser(null)
    }
    window.addEventListener(AUTH_SESSION_CLEARED_EVENT, handleSessionCleared)
    return () => window.removeEventListener(AUTH_SESSION_CLEARED_EVENT, handleSessionCleared)
  }, [])

  const logout = useCallback(async () => {
    try {
      await logoutApi()
    } catch (err) {
      // Surface non-network logout errors in diagnostics while still clearing local state.
      if (err && err.name !== 'TypeError') {
        console.warn('Logout request failed:', err)
      }
    } finally {
      clearTrialSession()
      clearOrgContext()
      setUser(null)
    }
  }, [])

  const expireSession = useCallback(() => {
    dropStoredSession()
    setUser(null)
  }, [])

  const value = useMemo(() => {
    const isPlatformAdmin = Boolean(user?.is_platform_admin)
    const orgGrants = Array.isArray(user?.org_grants) ? user.org_grants : []
    const orgMemberships = Array.isArray(user?.org_memberships) ? user.org_memberships : []
    const orgRoles = Object.fromEntries(
      orgMemberships.map((grant) => [grant.org_id, grant.role]),
    )
    const mustChangePassword = Boolean(user?.must_change_password)
    const mfaEnrollmentRequired = Boolean(user?.mfa_enrollment_required)
    return {
      user,
      isAuthenticated: Boolean(user),
      isPlatformAdmin,
      orgGrants,
      orgMemberships,
      orgRoles,
      mustChangePassword,
      mfaEnrollmentRequired,
      isLoading,
      sessionHold,
      retrySession: bootstrapSession,
      login,
      startTrial,
      loginVendor,
      loginOrg,
      changePassword,
      logout,
      expireSession,
      refreshProfile: loadProfile,
      loadProfile,
    }
  }, [user, isLoading, sessionHold, login, startTrial, loginVendor, loginOrg, changePassword, logout, expireSession, loadProfile, bootstrapSession])

  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>
}

AuthProvider.propTypes = {
  children: PropTypes.node.isRequired,
}

export const useAuth = () => {
  const ctx = useContext(AuthContext)
  if (!ctx) {
    throw new Error('useAuth must be used within AuthProvider')
  }
  return ctx
}

export const useOptionalAuth = () => useContext(AuthContext) || { isAuthenticated: false, user: null }
