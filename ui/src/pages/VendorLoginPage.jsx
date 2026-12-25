import { useState } from 'react'
import { Link, Navigate, useLocation } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { bootstrapLoginDefaults, showBootstrapLogin } from '../lib/bootstrap-login'
import { resolveSignedInRedirect } from '../lib/post-login-redirect'
import { AuthApiError } from '../studio/auth-api'
import { STUDIO_TITLE } from '../studio/copy'

const VendorLoginPage = () => {
  const { login, loginVendor, logout, isAuthenticated, isLoading, user } = useAuth()
  const navigate = useSafeNavigate('/admin')
  const location = useLocation()
  const defaults = bootstrapLoginDefaults()
  const identityLabel = showBootstrapLogin ? 'Email or bootstrap username' : 'Email'
  const [emailOrUsername, setEmailOrUsername] = useState(defaults.username)
  const [password, setPassword] = useState('')
  const [mfaCode, setMfaCode] = useState('')
  const [mfaStep, setMfaStep] = useState(false)
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  if (!isLoading && isAuthenticated && user?.is_platform_admin) {
    const redirectTo = resolveSignedInRedirect(user, location.state?.from)
    return <Navigate to={redirectTo} replace />
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      const trimmed = emailOrUsername.trim()
      const profile = trimmed.includes('@')
        ? await login(trimmed, password, mfaCode.trim())
        : await loginVendor(trimmed, password, mfaCode.trim())
      if (!profile?.is_platform_admin) {
        await logout()
        setError('Vendor platform access requires a platform administrator account.')
        return
      }
      const redirectTo = resolveSignedInRedirect(profile, location.state?.from)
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
        setError('That admin email or password did not match. Check both and try again, or return to workspace sign-in.')
      } else if (message.includes('Too many login attempts') || message.includes('Rate limit exceeded')) {
        setError('Too many sign-in attempts. Wait a minute, then try again.')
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
        <p className="mt-1 text-sm text-slate-600">
          Platform admin sign-in. Visitors should use workspace sign-in.
        </p>
        <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
          <label className="block text-sm font-medium text-slate-700">
            <span className="block">{identityLabel}</span>
            <input
              type="text"
              autoComplete="username"
              required
              value={emailOrUsername}
              onChange={(e) => setEmailOrUsername(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-600"
              aria-label={identityLabel}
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
            <p className="text-sm text-red-600" role="alert">
              {error}
            </p>
          )}
          <Button type="submit" className="w-full" disabled={submitting || isLoading} aria-label="Sign in">
            {submitting ? 'Signing in…' : 'Sign in'}
          </Button>
        </form>
        <p className="mt-4 text-center text-sm text-slate-600">
          <Link to="/login" className="text-indigo-600 hover:underline">
            Workspace sign in
          </Link>
        </p>
      </div>
    </div>
  )
}

export default VendorLoginPage
