import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { resolvePostLoginDestination } from '../lib/post-login-redirect'
import { AuthApiError, exchangeSocialToken } from '../studio/auth-api'

const readExchangeToken = () => {
  const hash = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash
  return (new URLSearchParams(hash).get('exchange') || '').trim()
}

const SocialCallbackPage = () => {
  const { loadProfile } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const [error, setError] = useState('')
  const [exchangeToken, setExchangeToken] = useState('')
  const [mfaCode, setMfaCode] = useState('')
  const [mfaStep, setMfaStep] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  const finishSignIn = async (token, code = '') => {
    await exchangeSocialToken(token, code)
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
      setError('This sign-in page opened without the one-time token. Start again from the sign-in page.')
      return
    }
    setExchangeToken(token)
    finishSignIn(token).catch((err) => {
      if (err instanceof AuthApiError && err.code === 'MFA_REQUIRED') {
        setMfaStep(true)
        return
      }
      setError('Social sign-in could not be completed. The one-time token may have expired. Start again from the sign-in page.')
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
            Social sign-in succeeded. Your organization also requires a code from your authenticator app.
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
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
        <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
          <h1 className="text-lg font-semibold text-slate-900">Sign-in did not finish</h1>
          <p className="mt-2 text-sm text-slate-600" role="alert">
            {error}
          </p>
          <Link
            to="/login"
            className="mt-6 inline-block rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
          >
            Back to sign in
          </Link>
        </div>
      </div>
    )
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <p className="text-sm text-slate-600">Finishing sign-in…</p>
    </div>
  )
}

export default SocialCallbackPage
