import { useEffect, useMemo, useState } from 'react'
import { Link, Navigate, useLocation, useSearchParams } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { buildTenantRoutes } from '../components/navigation/nav-routes'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { bootstrapLoginDefaults } from '../lib/bootstrap-login'
import { setActiveOrgIdCache } from '../lib/active-org-id'
import { sanitizeInternalPath } from '../lib/safe-internal-path'
import { resolveApiUrl } from '../lib/api-base-url'
import { getSsoStatus } from '../lib/org-admin-api'
import { AuthApiError } from '../studio/auth-api'
import { STUDIO_TITLE } from '../studio/copy'

const postLoginPath = (profile, orgId) => {
  if (profile?.must_change_password) return '/change-password'
  if (profile?.mfa_enrollment_required) return '/enroll-mfa'
  const trimmed = String(orgId || '').trim()
  if (trimmed) return buildTenantRoutes(trimmed).home
  return '/app/home'
}

const OrgLoginPage = () => {
  const { loginOrg, isAuthenticated, isLoading, user } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const defaults = useMemo(() => bootstrapLoginDefaults(), [])
  const orgFromUrl = (searchParams.get('org') || '').trim()
  const [username, setUsername] = useState(defaults.username)
  const [orgId, setOrgId] = useState(orgFromUrl || defaults.orgId)
  const [password, setPassword] = useState('')
  const [mfaCode, setMfaCode] = useState('')
  const [mfaStep, setMfaStep] = useState(false)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [ssoEnabled, setSsoEnabled] = useState(false)
  const hideOrgField = Boolean(orgFromUrl)

  useEffect(() => {
    if (searchParams.get('sso_error')) {
      setError('SSO sign-in did not finish. Start SSO again, or sign in with your organization account.')
    }
  }, [searchParams])

  useEffect(() => {
    const oid = (orgFromUrl || orgId || '').trim().toLowerCase()
    if (!oid) {
      setSsoEnabled(false)
      return
    }
    getSsoStatus(oid)
      .then((res) => setSsoEnabled(Boolean(res?.enabled)))
      .catch(() => setSsoEnabled(false))
  }, [orgFromUrl, orgId])

  if (!isLoading && isAuthenticated) {
    const redirectTo = sanitizeInternalPath(
      location.state?.from,
      postLoginPath(user, orgId),
    )
    return <Navigate to={redirectTo} replace />
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      const trimmedOrgId = orgId.trim().toLowerCase()
      const profile = await loginOrg(username.trim(), trimmedOrgId, password, mfaCode.trim())
      setActiveOrgIdCache(trimmedOrgId)
      const redirectTo = sanitizeInternalPath(
        location.state?.from,
        postLoginPath(profile, trimmedOrgId),
      )
      navigate(redirectTo, { replace: true })
    } catch (err) {
      if (err instanceof AuthApiError && err.code === 'MFA_REQUIRED') {
        setMfaStep(true)
        setError('Enter the code from your authenticator app.')
        return
      }
      const message = err instanceof Error ? err.message : 'Login failed.'
      if (mfaStep && message.includes('authenticator code')) {
        setError('That authenticator code did not match. Try again.')
      } else if (message === 'Invalid credentials.') {
        setError('That organization account or password did not match. Check both and try again.')
      } else if (message.includes('Too many login attempts') || message.includes('Rate limit exceeded')) {
        setError('Too many sign-in attempts. Wait a minute, then try again.')
      } else if (message.includes('Password login is disabled')) {
        setError('This organization requires SSO. Use Sign in with SSO.')
      } else {
        setError(message)
      }
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">{STUDIO_TITLE}</h1>
        <p className="mt-1 text-sm text-slate-600">Organization bootstrap sign in (dev)</p>
        <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
          {!hideOrgField && (
            <label className="block text-sm font-medium text-slate-700">
              <span className="block">Organization ID</span>
              <input
                type="text"
                required
                value={orgId}
                onChange={(e) => setOrgId(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-600"
                aria-label="Organization ID"
              />
            </label>
          )}
          {hideOrgField && (
            <p className="text-sm text-slate-600">
              Organization: <span className="font-medium text-slate-900">{orgFromUrl}</span>
            </p>
          )}
          <label className="block text-sm font-medium text-slate-700">
            <span className="block">Username</span>
            <input
              type="text"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-600"
              aria-label="Username"
            />
          </label>
          <label className="block text-sm font-medium text-slate-700">
            <span className="block">Password</span>
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-600"
              aria-label="Password"
            />
          </label>
          {mfaStep && (
            <label className="block text-sm font-medium text-slate-700">
              <span className="block">Authenticator code</span>
              <input
                type="text"
                inputMode="numeric"
                autoComplete="one-time-code"
                required
                value={mfaCode}
                onChange={(e) => setMfaCode(e.target.value)}
                className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-600"
                aria-label="MFA code"
              />
            </label>
          )}
          {error && (
            <p className="text-sm text-red-700" role="alert">
              {error}
            </p>
          )}
          {searchParams.get('sso_error') && ssoEnabled ? (
            <a
              href={resolveApiUrl(
                `/api/auth/sso/${encodeURIComponent((orgFromUrl || orgId).trim().toLowerCase())}/authorize`,
              )}
              className="block text-center text-sm text-indigo-700 hover:underline"
            >
              Try SSO again
            </a>
          ) : null}
          <Button type="submit" className="w-full" disabled={submitting || isLoading} aria-label="Sign in">
            {submitting ? 'Signing in…' : 'Sign in'}
          </Button>
        </form>
        {ssoEnabled && (
          <a
            href={resolveApiUrl(
              `/api/auth/sso/${encodeURIComponent((orgFromUrl || orgId).trim().toLowerCase())}/authorize`,
            )}
            className="mt-4 block text-center text-sm text-indigo-600 hover:underline"
          >
            Sign in with SSO
          </a>
        )}
        <p className="mt-4 text-center text-sm text-slate-600">
          <Link to="/login" className="text-indigo-600 hover:underline">
            Back to workspace sign in
          </Link>
        </p>
      </div>
    </div>
  )
}

export default OrgLoginPage
