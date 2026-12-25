import PropTypes from 'prop-types'
import { useEffect, useLayoutEffect, useMemo, useState } from 'react'
import { Navigate, useLocation } from 'react-router-dom'
import { buildTenantRoutes } from '../components/navigation/nav-routes'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { setActiveOrgIdCache } from '../lib/active-org-id'
import { rememberSelectedOrgId } from '../lib/post-login-redirect'
import { sanitizeInternalPath } from '../lib/safe-internal-path'
import { listOrganizations } from '../studio/org-api'
import { STUDIO_TITLE } from '../studio/copy'

const SingleOrgRedirect = ({ orgId, to }) => {
  useLayoutEffect(() => {
    setActiveOrgIdCache(orgId)
    rememberSelectedOrgId(orgId)
  }, [orgId])
  return <Navigate to={to} replace />
}

SingleOrgRedirect.propTypes = {
  orgId: PropTypes.string.isRequired,
  to: PropTypes.string.isRequired,
}

const OrgPickerPage = () => {
  const { isAuthenticated, isLoading, orgGrants, user, logout } = useAuth()
  const navigate = useSafeNavigate('/login')
  const location = useLocation()
  const [orgs, setOrgs] = useState([])
  const [loadingOrgs, setLoadingOrgs] = useState(true)
  const [error, setError] = useState('')

  const grantSet = useMemo(
    () => new Set((orgGrants || []).map((orgId) => String(orgId).trim()).filter(Boolean)),
    [orgGrants],
  )

  useEffect(() => {
    if (!isAuthenticated || grantSet.size === 0) return
    let cancelled = false
    const load = async () => {
      setLoadingOrgs(true)
      setError('')
      try {
        const data = await listOrganizations()
        const items = Array.isArray(data?.organizations) ? data.organizations : []
        const allowed = items.filter((org) => grantSet.has(org.id))
        if (!cancelled) setOrgs(allowed)
      } catch (err) {
        if (!cancelled) {
          setError(err instanceof Error ? err.message : 'Failed to load organizations.')
        }
      } finally {
        if (!cancelled) setLoadingOrgs(false)
      }
    }
    load()
    return () => {
      cancelled = true
    }
  }, [isAuthenticated, grantSet])

  if (!isLoading && !isAuthenticated) {
    return <Navigate to="/login" replace state={{ from: location.pathname }} />
  }

  if (!isLoading && user?.must_change_password) {
    return <Navigate to="/change-password" replace />
  }

  if (!isLoading && user?.mfa_enrollment_required) {
    return <Navigate to="/enroll-mfa" replace />
  }

  if (!isLoading && grantSet.size === 0) {
    return <Navigate to="/login/no-access" replace />
  }

  if (!isLoading && grantSet.size === 1) {
    const orgId = [...grantSet][0]
    const redirectTo = sanitizeInternalPath(location.state?.from, buildTenantRoutes(orgId).home)
    return <SingleOrgRedirect orgId={orgId} to={redirectTo} />
  }

  const handleSelectOrg = (orgId) => {
    const trimmed = String(orgId || '').trim()
    if (!trimmed || !grantSet.has(trimmed)) return
    setActiveOrgIdCache(trimmed)
    rememberSelectedOrgId(trimmed)
    const redirectTo = sanitizeInternalPath(location.state?.from, buildTenantRoutes(trimmed).home)
    navigate(redirectTo, { replace: true })
  }

  const fallbackOrgs = [...grantSet].map((orgId) => ({ id: orgId, display_name: orgId }))
  const choices = orgs.length > 0 ? orgs : fallbackOrgs

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">{STUDIO_TITLE}</h1>
        <p className="mt-1 text-sm text-slate-600">Choose a workspace</p>
        {error && (
          <p className="mt-3 text-sm text-red-600" role="alert">
            {error} Choose a workspace below, or sign out and sign in again.
          </p>
        )}
        {loadingOrgs ? (
          <p className="mt-6 text-sm text-slate-500">Loading workspaces…</p>
        ) : (
          <ul className="mt-6 space-y-2" aria-label="Organization workspaces">
            {choices.map((org) => (
              <li key={org.id}>
                <button
                  type="button"
                  onClick={() => handleSelectOrg(org.id)}
                  className="w-full rounded-md border border-slate-300 px-4 py-3 text-left text-sm hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-indigo-600"
                  aria-label={`Open workspace ${org.display_name || org.id}`}
                >
                  <span className="font-medium text-slate-900">{org.display_name || org.id}</span>
                  {org.display_name && org.display_name !== org.id && (
                    <span className="mt-0.5 block text-xs text-slate-500">{org.id}</span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        )}
        <button
          type="button"
          onClick={() => logout()}
          className="mt-6 block w-full text-center text-sm text-slate-600 hover:underline"
        >
          Sign out
        </button>
      </div>
    </div>
  )
}

export default OrgPickerPage
