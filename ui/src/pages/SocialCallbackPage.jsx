import { useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { MfaChallengeField } from '../components/auth/MfaChallengeField'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { resolveSignedInRedirect } from '../lib/post-login-redirect'
import { AuthApiError, exchangeSocialToken } from '../studio/auth-api'

const readCallbackFragment = () => {
  const hash = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash
  const params = new URLSearchParams(hash)
  return {
    token: (params.get('exchange') || '').trim(),
    nextPath: (params.get('next') || '').trim(),
  }
}

const SocialCallbackPage = () => {
  const { loadProfile } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const [error, setError] = useState('')
  const [exchangeToken, setExchangeToken] = useState('')
  const nextPathRef = useRef('')
  const [mfaCode, setMfaCode] = useState('')
  const [mfaStep, setMfaStep] = useState(false)
  const [useRecoveryCode, setUseRecoveryCode] = useState(false)
  const [submitting, setSubmitting] = useState(false)

  const finishSignIn = async (token, code = '', nextPath = '') => {
    await exchangeSocialToken(token, code)
    const profile = await loadProfile()
    const target = resolveSignedInRedirect(profile, nextPath || nextPathRef.current)
    navigate(target, { replace: true })
  }

  useEffect(() => {
    const { token, nextPath } = readCallbackFragment()
    nextPathRef.current = nextPath
    if (window.location.hash) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`)
    }
    if (!token) {
      setError('This sign-in page opened without the one-time token. Start again from the sign-in page.')
      return
    }
    setExchangeToken(token)
    finishSignIn(token, '', nextPath).catch((err) => {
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
      await finishSignIn(exchangeToken, mfaCode.trim(), nextPathRef.current)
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
            <MfaChallengeField
              id="social-mfa-code"
              value={mfaCode}
              onChange={setMfaCode}
              useRecoveryCode={useRecoveryCode}
              onToggleRecoveryCode={setUseRecoveryCode}
              disabled={submitting}
              autoFocus
            />
            {error && (
              <p className="text-sm text-rose-700" role="alert">
                {error}
              </p>
            )}
            <Button type="submit" disabled={submitting} className="w-full">
              {submitting ? 'Verifying…' : 'Verify and sign in'}
            </Button>
          </form>
        </div>
      </div>
    )
  }

  if (error) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
        <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
          <h1 className="text-lg font-semibold text-slate-900">Social sign-in could not finish</h1>
          <p className="mt-3 text-sm text-slate-600" role="alert">
            {error}
          </p>
          <div className="mt-6">
            <Link
              to="/login"
              className="inline-flex w-full items-center justify-center rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
            >
              Back to sign in
            </Link>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 text-sm text-slate-600">
      Completing sign-in…
    </div>
  )
}

export default SocialCallbackPage
