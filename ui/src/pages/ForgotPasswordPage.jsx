import { APP_NAME } from '../lib/product-brand'
import { useEffect, useMemo, useState } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router-dom'
import AuthCardLayout from '../components/auth/AuthCardLayout'
import PasswordRequirements, {
  DEFAULT_PASSWORD_POLICY,
  evaluatePasswordPolicy,
} from '../components/auth/PasswordRequirements'
import { Button } from '../components/ui/button'
import { OtpInput } from '../components/auth/OtpInput'
import TurnstileWidget from '../components/auth/TurnstileWidget'
import { useOptionalAuth } from '../context/AuthContext'
import { resolvePostLoginDestination } from '../lib/post-login-redirect'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import {
  confirmPasswordReset,
  fetchAuthPublicConfig,
  requestPasswordReset,
} from '../studio/auth-api'

const ForgotPasswordPage = () => {
  const [searchParams] = useSearchParams()
  const navigate = useSafeNavigate('/login')
  const { isAuthenticated, user } = useOptionalAuth()
  const [config, setConfig] = useState({
    email_delivery_configured: false,
    password_policy: DEFAULT_PASSWORD_POLICY,
    turnstile_site_key: null,
  })
  const [configLoaded, setConfigLoaded] = useState(false)

  const [step, setStep] = useState('email') // 'email' | 'reset'
  const [email, setEmail] = useState(() => (searchParams.get('email') || '').trim())
  const [code, setCode] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [cooldown, setCooldown] = useState(0)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [turnstileToken, setTurnstileToken] = useState('')
  const [turnstileResetKey, setTurnstileResetKey] = useState(0)

  useEffect(() => {
    let cancelled = false
    fetchAuthPublicConfig()
      .then((data) => {
        if (!cancelled && data) {
          setConfig({
            email_delivery_configured: Boolean(data.email_delivery_configured),
            password_policy: data.password_policy || DEFAULT_PASSWORD_POLICY,
            turnstile_site_key: data.turnstile_site_key || null,
          })
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setConfigLoaded(true)
      })
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (cooldown <= 0) return undefined
    const timer = window.setInterval(() => {
      setCooldown((prev) => (prev <= 1 ? 0 : prev - 1))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [cooldown])

  const passwordCheck = useMemo(
    () => evaluatePasswordPolicy(newPassword, config.password_policy),
    [newPassword, config.password_policy],
  )
  const passwordsMismatch = Boolean(confirmPassword) && newPassword !== confirmPassword

  const handleRequestCode = async (event) => {
    event.preventDefault()
    setError('')
    setInfo('')
    const trimmed = email.trim()
    if (!trimmed || !trimmed.includes('@')) {
      setError('Enter a valid email address.')
      return
    }
    setSubmitting(true)
    try {
      const res = await requestPasswordReset(trimmed, turnstileToken)
      setStep('reset')
      setCooldown(Number(res?.resend_cooldown_seconds) || 60)
      setInfo(res?.message || 'If an account exists for that email, a 6-digit verification code has been sent.')
    } catch (err) {
      setTurnstileResetKey((k) => k + 1)
      setError(err instanceof Error ? err.message : 'Unable to send a reset code right now.')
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
      const res = await requestPasswordReset(email.trim())
      setCooldown(Number(res?.resend_cooldown_seconds) || 60)
      setInfo(res?.message || 'A new 6-digit code has been sent if an account exists.')
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to resend reset code right now.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleResetPassword = async (event) => {
    event.preventDefault()
    setError('')
    setInfo('')
    const cleaned = code.trim()
    if (!/^\d{6}$/.test(cleaned)) {
      setError('Enter the 6-digit verification code.')
      return
    }
    if (!passwordCheck.allMet) {
      setError(`Password must be at least ${config.password_policy.min_length} characters.`)
      return
    }
    if (newPassword !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }
    setSubmitting(true)
    try {
      await confirmPasswordReset({
        email: email.trim(),
        code: cleaned,
        newPassword,
      })
      navigate(`/login?reset=1&email=${encodeURIComponent(email.trim())}`, {
        replace: true,
        state: { resetSuccess: true },
      })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to reset your password.')
    } finally {
      setSubmitting(false)
    }
  }

  if (isAuthenticated && user) {
    return <Navigate to={resolvePostLoginDestination(user).path} replace />
  }

  const footer = (
    <div className="space-y-1 text-center text-sm text-slate-600">
      <p>
        Remember your password?{' '}
        <Link to="/login" className="font-medium text-indigo-600 hover:text-indigo-800 hover:underline">
          Back to sign in
        </Link>
      </p>
      <p className="text-xs text-slate-500">
        New to {APP_NAME}?{' '}
        <Link to="/signup" className="font-medium text-indigo-600 hover:text-indigo-800 hover:underline">
          Create an account
        </Link>
      </p>
    </div>
  )

  if (configLoaded && !config.email_delivery_configured) {
    return (
      <AuthCardLayout subtitle="Password assistance" footer={footer}>
        <h2 className="text-lg font-semibold text-slate-900">Password reset unavailable</h2>
        <p className="mt-2 text-sm text-slate-600">
          Automated email password reset is not enabled on this server yet because outbound email (SMTP) is not configured.
          Contact your workspace administrator to reset your password.
        </p>
        <div className="mt-5">
          <Link
            to="/login"
            className="flex w-full items-center justify-center rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-700"
          >
            Back to sign in
          </Link>
        </div>
      </AuthCardLayout>
    )
  }

  return (
    <AuthCardLayout subtitle="Password assistance" footer={footer}>
      <h2 className="text-lg font-semibold text-slate-900">
        {step === 'email' ? 'Password assistance' : 'Choose a new password'}
      </h2>

      {info && (
        <p className="mt-3 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-2 text-sm text-indigo-900" role="status">
          {info}
        </p>
      )}
      {error && (
        <p className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">
          {error}
        </p>
      )}

      {step === 'email' ? (
        <form onSubmit={handleRequestCode} className="mt-4 space-y-4">
          <p className="text-sm text-slate-600">
            Enter the email address associated with your {APP_NAME} account. We will send a 6-digit verification code.
          </p>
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
          <TurnstileWidget siteKey={config.turnstile_site_key} onVerify={setTurnstileToken} resetKey={turnstileResetKey} />
          <Button type="submit" disabled={submitting} className="w-full py-2.5">
            {submitting ? 'Sending code…' : 'Continue'}
          </Button>
        </form>
      ) : (
        <form onSubmit={handleResetPassword} className="mt-4 space-y-4">
          <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-sm">
            <span className="truncate font-medium text-slate-800">{email.trim()}</span>
            <button
              type="button"
              onClick={() => {
                setStep('email')
                setCode('')
                setError('')
                setInfo('')
              }}
              className="ml-3 shrink-0 text-xs font-medium text-indigo-600 hover:text-indigo-800 hover:underline"
            >
              Change
            </button>
          </div>

          <label className="block">
            <span className="text-sm font-medium text-slate-700">6-digit verification code</span>
            <input
              type="text"
              inputMode="numeric"
              maxLength={6}
              value={code}
              onChange={(e) => setCode(e.target.value.replace(/\D/g, '').slice(0, 6))}
              required
              autoComplete="one-time-code"
              autoFocus
              placeholder="000000"
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-center text-lg font-semibold tracking-[0.4em] text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
            />
          </label>

          <div>
            <label htmlFor="reset-new-password" className="text-sm font-medium text-slate-700">
              New password
            </label>
            <div className="relative mt-1.5">
              <input
                id="reset-new-password"
                type={showPassword ? 'text' : 'password'}
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                required
                autoComplete="new-password"
                className="w-full rounded-lg border border-slate-300 px-3 py-2.5 pr-16 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
              />
              <button
                type="button"
                onClick={() => setShowPassword((prev) => !prev)}
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                className="absolute inset-y-0 right-2 flex items-center px-2 text-xs font-medium text-slate-600 hover:text-slate-900"
              >
                {showPassword ? 'Hide' : 'Show'}
              </button>
            </div>
            <PasswordRequirements password={newPassword} policy={config.password_policy} />
          </div>

          <label className="block">
            <span className="text-sm font-medium text-slate-700">Re-enter new password</span>
            <input
              type={showPassword ? 'text' : 'password'}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              required
              autoComplete="new-password"
              className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
            />
            {passwordsMismatch && (
              <span className="mt-1 block text-xs text-rose-600" role="alert">
                Passwords do not match.
              </span>
            )}
          </label>

          <Button type="submit" disabled={submitting || passwordsMismatch} className="w-full py-2.5">
            {submitting ? 'Updating password…' : 'Reset password'}
          </Button>

          <div className="text-center">
            <button
              type="button"
              disabled={cooldown > 0 || submitting}
              onClick={handleResend}
              className="text-xs font-medium text-indigo-600 hover:text-indigo-800 hover:underline disabled:cursor-not-allowed disabled:text-slate-400"
            >
              {cooldown > 0 ? `Resend code in ${cooldown}s` : 'Resend verification code'}
            </button>
          </div>
        </form>
      )}
    </AuthCardLayout>
  )
}

export default ForgotPasswordPage
