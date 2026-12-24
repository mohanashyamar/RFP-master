import PropTypes from 'prop-types'
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from 'react'
import { clearOrgContext } from '../lib/active-org-id'
import { clearAuthSession, hasAuthSession } from '../lib/auth-session'
import {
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

export const AuthProvider = ({ children }) => {
  const [user, setUser] = useState(null)
  const [isLoading, setIsLoading] = useState(true)

  const loadProfile = useCallback(async () => {
    const profile = await fetchMe()
    setUser(profile)
    return profile
  }, [])

  useEffect(() => {
    let cancelled = false
    const bootstrap = async () => {
      if (!hasAuthSession()) {
        if (!cancelled) setIsLoading(false)
        return
      }
      try {
        await refreshSession()
        await loadProfile()
      } catch {
        if (isTrialSessionMarked()) rememberSessionEnd('trial_expired')
        clearAuthSession()
        clearTrialSession()
        if (!cancelled) setUser(null)
      } finally {
        if (!cancelled) setIsLoading(false)
      }
    }
    bootstrap()
    return () => {
      cancelled = true
    }
  }, [loadProfile])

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

  const logout = useCallback(async () => {
    try {
      await logoutApi()
    } catch {
      // Tokens are already cleared. The UI must still leave the signed-in state.
    } finally {
      clearTrialSession()
      clearOrgContext()
      setUser(null)
    }
  }, [])

  const expireSession = useCallback(() => {
    if (isTrialSessionMarked()) rememberSessionEnd('trial_expired')
    clearAuthSession()
    clearTrialSession()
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
  }, [user, isLoading, login, startTrial, loginVendor, loginOrg, changePassword, logout, expireSession, loadProfile])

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
