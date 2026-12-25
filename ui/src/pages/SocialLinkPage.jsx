import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import AuthCardLayout from '../components/auth/AuthCardLayout'
import { Button } from '../components/ui/button'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { resolveSignedInRedirect } from '../lib/post-login-redirect'
import { AuthApiError, confirmSocialLink, previewSocialLink } from '../studio/auth-api'

const readTokenFromHash = () => {
  const hash = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash
  return (new URLSearchParams(hash).get('token') || '').trim()
}

const SocialLinkPage = () => {
  const { loadProfile } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const [token, setToken] = useState('')
  const [preview, setPreview] = useState(null)
  const [loading, setLoading] = useState(true)
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [mfaCode, setMfaCode] = useState('')
  const [mfaStep, setMfaStep] = useState(false)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    const raw = readTokenFromHash()
    if (window.location.hash) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`)
    }
    if (!raw) {
      setError('This link session is missing or expired. Start social sign-in again from the sign-in page.')
      setLoading(false)
      return
    }
    setToken(raw)
    previewSocialLink(raw)
      .then((data) => {
        setPreview(data)
      })
      .catch((err) => {
        setError(
          err instanceof Error
            ? err.message
            : 'This link session has expired. Start social sign-in again.',
        )
      })
      .finally(() => setLoading(false))
  }, [])

  const handleConfirm = async (event) => {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      const result = await confirmSocialLink({
        token,
        password,
        mfaCode: mfaStep ? mfaCode.trim() : '',
      })
      const profile = await loadProfile()
      navigate(resolveSignedInRedirect(profile, result?.return_to || ''), { replace: true })
    } catch (err) {
      if (err instanceof AuthApiError && err.code === 'MFA_REQUIRED') {
        setMfaStep(true)
        setError('')
      } else {
        setError(
          err instanceof Error
            ? err.message
            : 'Could not verify your password. Check your password and try again.',
        )
      }
    } finally {
      setSubmitting(false)
    }
  }

  const footer = (
    <p className="text-center text-sm text-slate-600">
      <Link to="/login" className="font-medium text-indigo-600 hover:text-indigo-800 hover:underline">
        Back to sign in
      </Link>
    </p>
  )

  return (
    <AuthCardLayout subtitle="Connect your social sign-in" footer={footer}>
      <h2 className="text-lg font-semibold text-slate-900">
        {preview ? `Link ${preview.provider_label} to your account` : 'Link social sign-in'}
      </h2>

      {loading ? (
        <p className="mt-4 text-sm text-slate-600">Loading your sign-in details…</p>
      ) : !preview ? (
        <div className="mt-4 space-y-4">
          <p className="rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">
            {error}
          </p>
          <Link
            to="/login"
            className="inline-flex w-full items-center justify-center rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-700"
          >
            Return to sign in
          </Link>
        </div>
      ) : (
        <>
          <p className="mt-2 text-sm text-slate-600">
            An account already exists for <strong className="text-slate-900">{preview.email}</strong>.
            Enter your existing password to confirm and link {preview.provider_label} to your account.
          </p>

          {error && (
            <p className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">
              {error}
            </p>
          )}

          <form onSubmit={handleConfirm} className="mt-5 space-y-4">
            <div>
              <label htmlFor="social-link-password" className="block text-sm font-medium text-slate-700">
                Existing password
              </label>
              <div className="relative mt-1.5">
                <input
                  id="social-link-password"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  autoComplete="current-password"
                  autoFocus={!mfaStep}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2.5 pr-16 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
                />
                <button
                  type="button"
                  onClick={() => setShowPassword((prev) => !prev)}
                  className="absolute inset-y-0 right-2 flex items-center px-2 text-xs font-medium text-slate-600 hover:text-slate-900"
                >
                  {showPassword ? 'Hide' : 'Show'}
                </button>
              </div>
            </div>

            {mfaStep && (
              <label className="block">
                <span className="text-sm font-medium text-slate-700">Authenticator code</span>
                <input
                  type="text"
                  inputMode="numeric"
                  autoComplete="one-time-code"
                  value={mfaCode}
                  onChange={(e) => setMfaCode(e.target.value)}
                  required
                  autoFocus
                  placeholder="6-digit code"
                  className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm tracking-widest text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
                />
              </label>
            )}

            <Button type="submit" disabled={submitting} className="w-full py-2.5">
              {submitting ? 'Linking…' : `Confirm & link ${preview.provider_label}`}
            </Button>
          </form>
        </>
      )}
    </AuthCardLayout>
  )
}

export default SocialLinkPage
