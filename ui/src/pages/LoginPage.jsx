import { useEffect, useMemo, useState } from 'react'
import { Link, Navigate, useLocation, useSearchParams } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { useAuth } from '../context/AuthContext'
import { fetchSocialProviders, fetchTrialStatus } from '../studio/auth-api'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { resolveApiUrl } from '../lib/api-base-url'
import { showBootstrapLogin } from '../lib/bootstrap-login'
import { getSsoStatus } from '../lib/org-admin-api'
import { resolvePostLoginDestination, resolveSignedInRedirect } from '../lib/post-login-redirect'
import { readWorkspaceOrgHint } from '../lib/workspace-sign-in-url'
import { AuthApiError } from '../studio/auth-api'
import { STUDIO_TITLE } from '../studio/copy'

const LoginPage = () => {
  const { login, startTrial, isAuthenticated, isLoading, user } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const orgHint = useMemo(() => readWorkspaceOrgHint(searchParams), [searchParams])
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [mfaCode, setMfaCode] = useState('')
  const [mfaStep, setMfaStep] = useState(false)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [ssoEnabled, setSsoEnabled] = useState(false)
  const [trialEnabled, setTrialEnabled] = useState(false)
  const [trialStarting, setTrialStarting] = useState(false)
  const [signInOptionsError, setSignInOptionsError] = useState('')
  const [socialProviders, setSocialProviders] = useState([])

  useEffect(() => {
    const socialError = searchParams.get('social_error')
    if (searchParams.get('sso_error')) {
      setError('SSO sign-in did not finish. Start SSO again, or sign in with your email and password.')
    } else if (searchParams.get('reason') === 'trial_expired') {
      setError('Your trial session ended. Start the demo again, or sign in with your own account.')
    } else if (socialError === 'unverified_email') {
      setError('That sign-in provider did not confirm a verified email. Use a verified account, or sign in with email and password.')
    } else if (socialError === 'account_exists') {
      setError('An account already uses this email. Sign in with that account. Social sign-in was not connected.')
    } else if (socialError === 'force_sso') {
      setError('Your organization requires its own sign-in. Open the sign-in link from your organization.')
    } else if (socialError) {
      setError('Social sign-in did not finish. Try again, or sign in with your email and password.')
    }
  }, [searchParams])

  useEffect(() => {
    let cancelled = false
    fetchTrialStatus()
      .then((status) => {
        if (!cancelled) setTrialEnabled(Boolean(status?.enabled))
      })
      .catch(() => {
        if (!cancelled) {
          setTrialEnabled(false)
          setSignInOptionsError('The demo could not be checked. Refresh the page to try again.')
        }
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    let cancelled = false
    fetchSocialProviders()
      .then((payload) => {
        if (!cancelled) {
          const enabled = (payload?.providers || []).filter((provider) => provider.enabled)
          setSocialProviders(enabled)
        }
      })
      .catch(() => {
        if (!cancelled) {
          setSocialProviders([])
          setSignInOptionsError('Sign-in options could not be checked. Refresh the page to try again.')
        }
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (!orgHint) {
      setSsoEnabled(false)
      return
    }
    getSsoStatus(orgHint)
      .then((res) => setSsoEnabled(Boolean(res?.enabled)))
      .catch(() => setSsoEnabled(false))
  }, [orgHint])

  if (!isLoading && isAuthenticated) {
    const redirectTo = resolveSignedInRedirect(user, location.state?.from, orgHint)
    return <Navigate to={redirectTo} replace />
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      const profile = await login(email.trim(), password, mfaCode.trim())
      const destination = resolvePostLoginDestination(profile, orgHint)
      if (destination.reason === 'no_org_grants' && !profile?.is_platform_admin) {
        navigate('/login/welcome', { replace: true })
        return
      }
      const redirectTo = resolveSignedInRedirect(profile, location.state?.from, orgHint)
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
        setError('That email or password did not match. Check both and try again.')
      } else if (message.includes('Too many login attempts') || message.includes('Rate limit exceeded')) {
        setError('Too many sign-in attempts. Wait a minute, then try again.')
      } else if (message.includes('Password login is disabled')) {
        setError('This organization requires SSO. Use Sign in with SSO, or open the sign-in link from your organization.')
      } else {
        setError(message)
      }
    } finally {
      setSubmitting(false)
    }
  }

  const handleKeyDown = (event) => {
    if (event.key === 'Enter') {
      void handleSubmit(event)
    }
  }

  const handleTrial = async () => {
    setError('')
    setTrialStarting(true)
    try {
      const profile = await startTrial()
      const destination = resolvePostLoginDestination(profile)
      navigate(destination.path, { replace: true })
    } catch (err) {
      const message = err instanceof Error ? err.message : 'The demo could not start.'
      if (message.includes('Too many trial sessions') || message.includes('Rate limit exceeded')) {
        setError('Too many demo sessions were started from this network. Wait a minute, then try again or sign in.')
      } else if (message.includes('not ready')) {
        setError('The demo workspace is still being prepared. Wait a moment and try again.')
      } else if (message.includes('not enabled')) {
        setError('The demo is not available right now. Sign in with your email and password.')
      } else {
        setError(message)
      }
    } finally {
      setTrialStarting(false)
    }
  }

  return (
    <div className="min-h-screen bg-gradient-to-b from-indigo-50 via-slate-50 to-white flex items-center justify-center px-4 py-10">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-lg shadow-indigo-100/60">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl flex items-center justify-center bg-indigo-600 text-white text-sm font-semibold">
            RS
          </div>
          <div>
            <h1 className="text-xl font-semibold text-slate-900">{STUDIO_TITLE}</h1>
            <p className="text-sm text-slate-600">
              {orgHint ? `Sign in to ${orgHint}` : 'Sign in to your workspace'}
            </p>
          </div>
        </div>
        <p className="mt-4 text-sm text-slate-500">
          Search indexed documents, review passages, and generate grounded answers.
        </p>
        {signInOptionsError && (
          <p className="mt-4 text-sm text-slate-700" role="status">
            {signInOptionsError}
          </p>
        )}
        {trialEnabled && (
          <div className="mt-6 rounded-xl border border-indigo-100 bg-indigo-50 p-4">
            <Button
              type="button"
              className="w-full"
              disabled={trialStarting || submitting || isLoading}
              onClick={handleTrial}
              aria-label="Try the demo"
            >
              {trialStarting ? 'Starting the demo…' : 'Try the demo'}
            </Button>
            <p className="mt-2 text-xs text-slate-600">
              Opens a read-only sample workspace. No account or password is required.
            </p>
          </div>
        )}
        {socialProviders.length > 0 && (
          <div className="mt-6 space-y-2">
            <p className="text-sm font-medium text-slate-700">Or continue with</p>
            {socialProviders.map((provider) => (
              <a
                key={provider.id}
                href={resolveApiUrl(`/api/auth/social/${provider.id}/authorize`)}
                className="flex w-full items-center justify-center rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-indigo-600"
              >
                Sign in with {provider.label}
              </a>
            ))}
          </div>
        )}
        <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
          <label className="block text-sm font-medium text-slate-700">
            <span className="block">Email</span>
            <input
              type="email"
              autoComplete="email"
              required
              value={email}
              onChange={(e) => setEmail(e.target.value)}
              onKeyDown={handleKeyDown}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-600"
              aria-label="Email address"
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
              onKeyDown={handleKeyDown}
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
          <Button type="submit" className="w-full" disabled={submitting || isLoading} aria-label="Sign in">
            {submitting ? 'Signing in…' : 'Sign in'}
          </Button>
        </form>
        <p className="mt-4 text-sm text-slate-600">
          Password reset is not available here. If you forgot your password, ask your organization
          administrator to send a new invitation or set a temporary password.
        </p>
        {ssoEnabled && orgHint && (
          <a
            href={resolveApiUrl(`/api/auth/sso/${encodeURIComponent(orgHint)}/authorize`)}
            className="mt-4 block text-center text-sm text-indigo-600 hover:underline"
          >
            {searchParams.get('sso_error') ? 'Try SSO again' : 'Sign in with SSO'}
          </a>
        )}
        {showBootstrapLogin && (
          <p className="mt-4 text-center text-xs text-slate-500">
            Dev tools:{' '}
            <Link to="/login/portal" className="text-indigo-600 hover:underline">
              bootstrap sign-in
            </Link>
          </p>
        )}
      </div>
    </div>
  )
}

export default LoginPage
