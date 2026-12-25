import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import AuthCardLayout from '../components/auth/AuthCardLayout'
import { Button } from '../components/ui/button'
import { OtpInput } from '../components/auth/OtpInput'
import {
  confirmSocialEmailOtp,
  previewSocialEmailVerify,
  sendSocialEmailOtp,
} from '../studio/auth-api'

const readTokenFromHash = () => {
  const hash = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash
  return (new URLSearchParams(hash).get('token') || '').trim()
}

const SocialEmailVerifyPage = () => {
  const [token, setToken] = useState('')
  const [preview, setPreview] = useState(null)
  const [loading, setLoading] = useState(true)
  const [step, setStep] = useState('email') // 'email' | 'otp'
  const [email, setEmail] = useState('')
  const [otpCode, setOtpCode] = useState('')
  const [cooldown, setCooldown] = useState(0)
  const [submitting, setSubmitting] = useState(false)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')

  useEffect(() => {
    const raw = readTokenFromHash()
    if (window.location.hash) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`)
    }
    if (!raw) {
      setError('This verification session is missing or expired. Start social sign-in again.')
      setLoading(false)
      return
    }
    setToken(raw)
    previewSocialEmailVerify(raw)
      .then((data) => {
        setPreview(data)
        if (data?.suggested_email) setEmail(data.suggested_email)
      })
      .catch((err) => {
        setError(
          err instanceof Error
            ? err.message
            : 'This verification session has expired. Start social sign-in again.',
        )
      })
      .finally(() => setLoading(false))
  }, [])

  useEffect(() => {
    if (cooldown <= 0) return undefined
    const timer = window.setInterval(() => {
      setCooldown((prev) => (prev <= 1 ? 0 : prev - 1))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [cooldown])

  const handleSendOtp = async (event) => {
    event.preventDefault()
    setError('')
    setInfo('')
    setSubmitting(true)
    try {
      const res = await sendSocialEmailOtp({ token, email: email.trim() })
      setStep('otp')
      setCooldown(Number(res?.resend_cooldown_seconds) || 60)
      setInfo(`We sent a 6-digit verification code to ${res?.email || email.trim()}.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not send verification code.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleConfirmOtp = async (event) => {
    event.preventDefault()
    setError('')
    setInfo('')
    const cleaned = otpCode.trim()
    if (!/^\d{6}$/.test(cleaned)) {
      setError('Enter the 6-digit verification code.')
      return
    }
    setSubmitting(true)
    try {
      const res = await confirmSocialEmailOtp({ token, email: email.trim(), code: cleaned })
      if (res?.status === 'link_required' && res.link_token) {
        window.location.assign(`/login/social/link#token=${encodeURIComponent(res.link_token)}`)
        return
      }
      if (res?.status === 'exchange_required' && res.exchange_token) {
        const nextFrag = res.return_to ? `&next=${encodeURIComponent(res.return_to)}` : ''
        window.location.assign(
          `/login/social/callback#exchange=${encodeURIComponent(res.exchange_token)}${nextFrag}`,
        )
        return
      }
      setError('Unexpected response while completing verification. Start sign-in again.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Verification failed. Try again.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleResend = async () => {
    if (cooldown > 0) return
    setError('')
    setInfo('')
    setSubmitting(true)
    try {
      const res = await sendSocialEmailOtp({ token, email: email.trim() })
      setCooldown(Number(res?.resend_cooldown_seconds) || 60)
      setInfo(`A new 6-digit code was sent to ${email.trim()}.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not resend verification code.')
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
    <AuthCardLayout subtitle="Verify your email address" footer={footer}>
      <h2 className="text-lg font-semibold text-slate-900">
        {preview ? `Finish ${preview.provider_label} sign-in` : 'Verify your email'}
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
            {preview.provider_label} did not share a verified email address. Enter your email below
            and we will send a 6-digit code to confirm it.
          </p>

          {info && (
            <p className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
              {info}
            </p>
          )}
          {error && (
            <p className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">
              {error}
              {error.includes('Create an account') && (
                <>
                  {' '}
                  <Link to="/signup" className="font-semibold underline hover:text-rose-900">
                    Create your account
                  </Link>
                </>
              )}
            </p>
          )}

          {step === 'email' ? (
            <form onSubmit={handleSendOtp} className="mt-5 space-y-4">
              <label className="block">
                <span className="text-sm font-medium text-slate-700">Email address</span>
                <input
                  type="email"
                  value={email}
                  onChange={(e) => setEmail(e.target.value)}
                  required
                  autoComplete="email"
                  autoFocus
                  placeholder="you@company.com"
                  className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
                />
              </label>
              <Button type="submit" disabled={submitting} className="w-full py-2.5">
                {submitting ? 'Sending code…' : 'Send verification code'}
              </Button>
            </form>
          ) : (
            <form onSubmit={handleConfirmOtp} className="mt-5 space-y-4">
              <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-sm">
                <span className="truncate font-medium text-slate-800">{email.trim()}</span>
                <button
                  type="button"
                  onClick={() => {
                    setStep('email')
                    setOtpCode('')
                    setError('')
                    setInfo('')
                  }}
                  className="ml-3 shrink-0 text-xs font-medium text-indigo-600 hover:underline"
                >
                  Change
                </button>
              </div>
              <label className="block">
                <span className="text-sm font-medium text-slate-700">6-digit verification code</span>
                <OtpInput id="social-email-otp-code" value={otpCode} onChange={setOtpCode} disabled={submitting} autoFocus placeholder="123456" />
              </label>
              <Button type="submit" disabled={submitting} className="w-full py-2.5">
                {submitting ? 'Verifying…' : 'Verify & continue'}
              </Button>
              <button
                type="button"
                onClick={handleResend}
                disabled={cooldown > 0 || submitting}
                className="w-full text-center text-xs font-medium text-indigo-600 hover:underline disabled:text-slate-400 disabled:no-underline"
              >
                {cooldown > 0 ? `Resend code in ${cooldown}s` : 'Resend verification code'}
              </button>
            </form>
          )}
        </>
      )}
    </AuthCardLayout>
  )
}

export default SocialEmailVerifyPage
