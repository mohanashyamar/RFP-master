import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { resolvePostLoginDestination } from '../lib/post-login-redirect'
import { AuthApiError, exchangeSsoToken } from '../studio/auth-api'

const readExchangeToken = () => {
  const hash = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash
  return (new URLSearchParams(hash).get('exchange') || '').trim()
}

const explainSsoError = (message) => {
  if (message === 'Missing SSO exchange token.') {
    return {
      title: 'SSO sign-in did not finish',
      detail:
        'This page opened without the one-time sign-in token. That usually means the identity provider returned you here directly, or the link was opened again after the token was already used.',
    }
  }
  return {
    title: 'SSO sign-in failed',
    detail:
      'The sign-in could not be completed. The one-time token may have expired or already been used. Return to sign in and start SSO again.',
  }
}

const SsoCallbackPage = () => {
  const { loadProfile } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const [error, setError] = useState('')
  const [exchangeToken, setExchangeToken] = useState('')
  const [mfaCode, setMfaCode] = useState('')
  const [mfaStep, setMfaStep] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  const finishSignIn = async (token, code = '') => {
    await exchangeSsoToken(token, code)
    const profile = await loadProfile()
    const destination = resolvePostLoginDestination(profile)
    navigate(destination.path, { replace: true })
  }

  useEffect(() => {
    const token = readExchangeToken()
    if (window.location.hash) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`)
    }
    if (!token) {
      setError('Missing SSO exchange token.')
      return
    }
    setExchangeToken(token)
    finishSignIn(token).catch((err) => {
      if (err instanceof AuthApiError && err.code === 'MFA_REQUIRED') {
        setMfaStep(true)
        return
      }
      setError(err instanceof Error ? err.message : 'SSO sign-in failed.')
    })
  }, [loadProfile, navigate])

  const handleMfa = async (event) => {
    event.preventDefault()
    setSubmitting(true)
    setError('')
    try {
      await finishSignIn(exchangeToken, mfaCode.trim())
    } catch (err) {
      setError(err instanceof Error ? err.message : 'That authenticator code did not match. Try again.')
    } finally {
      setSubmitting(false)
    }
  }

  if (mfaStep) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
        <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
          <h1 className="text-lg font-semibold text-slate-900">Enter your authenticator code</h1>
          <p className="mt-2 text-sm text-slate-600">
            SSO succeeded. Your organization also requires a code from your authenticator app.
          </p>
          <form className="mt-6 space-y-4" onSubmit={handleMfa}>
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
            {error && (
              <p className="text-sm text-red-700" role="alert">
                {error}
              </p>
            )}
            <Button type="submit" className="w-full" disabled={submitting}>
              {submitting ? 'Checking…' : 'Continue'}
            </Button>
          </form>
          <Link to="/login" className="mt-4 block text-center text-sm text-indigo-600 hover:underline">
            Back to sign in
          </Link>
        </div>
      </div>
    )
  }

  if (error) {
    const explanation = explainSsoError(error)
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
        <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
          <h1 className="text-lg font-semibold text-slate-900">{explanation.title}</h1>
          <p className="mt-2 text-sm text-slate-600" role="alert">
            {explanation.detail}
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Link
              to="/login"
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
            >
              Back to sign in
            </Link>
            <Link
              to="/login"
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              Try again
            </Link>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 text-sm text-slate-600">
      Completing SSO sign-in…
    </div>
  )
}

export default SsoCallbackPage
