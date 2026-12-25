import { useEffect, useMemo, useState } from 'react'
import { Link, Navigate, useSearchParams } from 'react-router-dom'
import AuthCardLayout from '../components/auth/AuthCardLayout'
import AuthModeTabs from '../components/auth/AuthModeTabs'
import PasswordRequirements, {
  DEFAULT_PASSWORD_POLICY,
  evaluatePasswordPolicy,
} from '../components/auth/PasswordRequirements'
import SocialProviderButtons from '../components/auth/SocialProviderButtons'
import TurnstileWidget from '../components/auth/TurnstileWidget'
import { Button } from '../components/ui/button'
import { OtpInput } from '../components/auth/OtpInput'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import {
  clearPendingSignupState,
  describeSocialError,
  getPendingSignupState,
  savePendingSignupState,
} from '../lib/auth-error-messages'
import { clearPendingInviteToken, savePendingInviteToken } from '../lib/pending-invite'
import { resolvePostLoginDestination, resolveSignedInRedirect } from '../lib/post-login-redirect'
import { sanitizeInternalPath } from '../lib/safe-internal-path'
import {
  fetchAuthPublicConfig,
  fetchSocialProviders,
  previewInvitation,
  resendSignUpCode,
  signUpAccount,
  verifySignUpCode,
} from '../studio/auth-api'

const SignUpPage = () => {
  const { isAuthenticated, isLoading, user, loadProfile } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const [searchParams] = useSearchParams()
  const inviteToken = useMemo(
    () => (searchParams.get('invite') || searchParams.get('token') || '').trim(),
    [searchParams],
  )
  const nextPath = useMemo(
    () => sanitizeInternalPath(searchParams.get('next') || '', ''),
    [searchParams],
  )
  const emailQueryParam = useMemo(() => (searchParams.get('email') || '').trim(), [searchParams])
  const resumeEmailParam = useMemo(() => {
    const resume = searchParams.get('resume') === '1'
    return resume && emailQueryParam ? emailQueryParam : ''
  }, [searchParams, emailQueryParam])

  const initialPending = useMemo(() => {
    if (resumeEmailParam) return { email: resumeEmailParam }
    return getPendingSignupState()
  }, [resumeEmailParam])

  const [invitePreview, setInvitePreview] = useState(null)
  const [socialProviders, setSocialProviders] = useState([])
  const [config, setConfig] = useState({
    self_signup_enabled: true,
    email_delivery_configured: false,
    password_policy: DEFAULT_PASSWORD_POLICY,
    terms_version: '2026-12-25',
    turnstile_site_key: null,
  })
  const [configLoaded, setConfigLoaded] = useState(false)

  const [step, setStep] = useState(initialPending ? 'verify' : 'details')
  const [name, setName] = useState('')
  const [email, setEmail] = useState(initialPending?.email || emailQueryParam || '')
  const [workspaceType, setWorkspaceType] = useState('personal') // 'personal' | 'team'
  const [companyName, setCompanyName] = useState('')
  const [workspaceName, setWorkspaceName] = useState('')
  const [password, setPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [acceptTerms, setAcceptTerms] = useState(false)
  const [otpCode, setOtpCode] = useState('')
  const [cooldown, setCooldown] = useState(0)
  const [error, setError] = useState('')
  const [info, setInfo] = useState(
    initialPending
      ? `Enter the 6-digit verification code sent to ${initialPending.email}, or request a new code.`
      : '',
  )
  const [submitting, setSubmitting] = useState(false)
  const [turnstileToken, setTurnstileToken] = useState('')
  const [turnstileResetKey, setTurnstileResetKey] = useState(0)

  useEffect(() => {
    const socialError = searchParams.get('social_error')
    const socialProvider = searchParams.get('provider')
    if (socialError) {
      setError(describeSocialError(socialError, socialProvider))
    }
  }, [searchParams])

  useEffect(() => {
    let cancelled = false
    fetchAuthPublicConfig()
      .then((data) => {
        if (!cancelled && data) {
          setConfig({
            self_signup_enabled: data.self_signup_enabled !== false,
            email_delivery_configured: Boolean(data.email_delivery_configured),
            password_policy: data.password_policy || DEFAULT_PASSWORD_POLICY,
            terms_version: data.terms_version || '2026-12-25',
            turnstile_site_key: data.turnstile_site_key || null,
          })
        }
      })
      .catch(() => {})
      .finally(() => {
        if (!cancelled) setConfigLoaded(true)
      })
    fetchSocialProviders()
      .then((data) => {
        if (!cancelled && Array.isArray(data?.providers)) {
          setSocialProviders(data.providers.filter((item) => item?.enabled))
        }
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [])

  useEffect(() => {
    if (!inviteToken) {
      setInvitePreview(null)
      return undefined
    }
    let cancelled = false
    savePendingInviteToken(inviteToken)
    previewInvitation(inviteToken)
      .then((data) => {
        if (!cancelled && data) {
          setInvitePreview(data)
          if (data.email) setEmail(data.email)
        }
      })
      .catch((err) => {
        if (!cancelled) {
          setInvitePreview(null)
          setError(err instanceof Error ? err.message : 'Invitation is invalid or expired.')
        }
      })
    return () => {
      cancelled = true
    }
  }, [inviteToken])

  useEffect(() => {
    if (cooldown <= 0) return undefined
    const timer = window.setInterval(() => {
      setCooldown((prev) => (prev <= 1 ? 0 : prev - 1))
    }, 1000)
    return () => window.clearInterval(timer)
  }, [cooldown])

  const workspacePlaceholder = useMemo(() => {
    const first = name.trim().split(/\s+/)[0]
    return first ? `${first}'s Workspace` : 'Personal Workspace'
  }, [name])

  const passwordCheck = useMemo(
    () => evaluatePasswordPolicy(password, config.password_policy),
    [password, config.password_policy],
  )
  const passwordsMismatch = Boolean(confirmPassword) && password !== confirmPassword

  const signInHref = useMemo(() => {
    const params = new URLSearchParams()
    if (inviteToken) params.set('invite', inviteToken)
    const carriedEmail = email.trim() || emailQueryParam
    if (carriedEmail) params.set('email', carriedEmail)
    const qs = params.toString()
    return qs ? `/login?${qs}` : '/login'
  }, [inviteToken, email, emailQueryParam])

  if (!isLoading && isAuthenticated) {
    return <Navigate to={resolveSignedInRedirect(user)} replace />
  }

  const finishAuthenticatedSignup = async (orgId) => {
    clearPendingInviteToken()
    clearPendingSignupState()
    const profile = await loadProfile()
    const destination = resolvePostLoginDestination(profile, orgId || '')
    if (nextPath) {
      navigate(resolveSignedInRedirect(profile, nextPath, orgId || ''), { replace: true })
      return
    }
    if (orgId) {
      navigate(`/app/orgs/${encodeURIComponent(orgId)}/home`, { replace: true })
      return
    }
    navigate(destination.path || '/app/home', { replace: true })
  }

  const handleCreateAccount = async (event) => {
    event.preventDefault()
    setError('')
    setInfo('')
    if (!name.trim()) {
      setError('Enter your name.')
      return
    }
    if (!invitePreview && workspaceType === 'team' && !companyName.trim()) {
      setError('Enter your company or team workspace name.')
      return
    }
    if (!passwordCheck.allMet) {
      setError(`Password must be at least ${config.password_policy.min_length} characters.`)
      return
    }
    if (password !== confirmPassword) {
      setError('Passwords do not match.')
      return
    }
    if (!acceptTerms) {
      setError('Please accept the Terms of Service and Privacy Policy to continue.')
      return
    }
    setSubmitting(true)
    try {
      const payload = {
        name: name.trim(),
        email: email.trim(),
        password,
        workspaceType: invitePreview ? 'personal' : workspaceType,
        companyName: !invitePreview && workspaceType === 'team' ? companyName.trim() : '',
        workspaceName: !invitePreview && workspaceType === 'personal' ? workspaceName.trim() : '',
        acceptTerms: true,
        termsVersion: config.terms_version || '2026-12-25',
        ...(turnstileToken ? { cfTurnstileToken: turnstileToken } : {}),
      }
      if (invitePreview && inviteToken) {
        payload.inviteToken = inviteToken
      }
      const result = await signUpAccount(payload)
      if (result?.status === 'verification_required') {
        const verifiedEmail = result.email || email.trim()
        savePendingSignupState(verifiedEmail)
        setEmail(verifiedEmail)
        setStep('verify')
        setCooldown(Number(result.resend_cooldown_seconds) || 60)
        setInfo(`We sent a 6-digit verification code to ${verifiedEmail}.`)
        return
      }
      if (result?.status === 'authenticated') {
        await finishAuthenticatedSignup(result.org_id)
      }
    } catch (err) {
      setTurnstileResetKey((k) => k + 1)
      setError(err instanceof Error ? err.message : 'Unable to create your account right now.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleVerifyOtp = async (event) => {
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
      const result = await verifySignUpCode({ email: email.trim(), code: cleaned })
      if (result?.status === 'authenticated') {
        await finishAuthenticatedSignup(result.org_id)
      }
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
      const res = await resendSignUpCode(email.trim())
      setCooldown(Number(res?.resend_cooldown_seconds) || 60)
      setInfo(`A new 6-digit code was sent to ${email.trim()}.`)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not resend verification code.')
    } finally {
      setSubmitting(false)
    }
  }

  const handleChangeEmail = () => {
    clearPendingSignupState()
    setStep('details')
    setOtpCode('')
    setError('')
    setInfo('')
  }

  const modeTabs = config.self_signup_enabled ? (
    <AuthModeTabs mode="signup" signInHref={signInHref} />
  ) : null

  const footer = (
    <p className="text-center text-sm text-slate-600">
      Already have an account?{' '}
      <Link to={signInHref} className="font-medium text-indigo-600 hover:text-indigo-800 hover:underline">
        Sign in
      </Link>
    </p>
  )

  if (configLoaded && !config.self_signup_enabled) {
    return (
      <AuthCardLayout subtitle="Create your workspace" footer={footer}>
        <h2 className="text-lg font-semibold text-slate-900">Sign-up is disabled</h2>
        <p className="mt-2 text-sm text-slate-600">
          Self-service account creation is turned off on this server. Ask your organization
          administrator to invite you, or sign in with an existing account.
        </p>
        <div className="mt-5">
          <Link
            to="/login"
            className="inline-flex w-full items-center justify-center rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-700"
          >
            Back to sign in
          </Link>
        </div>
      </AuthCardLayout>
    )
  }

  return (
    <AuthCardLayout
      subtitle={
        step === 'verify'
          ? 'Verify your email address'
          : invitePreview
            ? `Join ${invitePreview.org_display_name || invitePreview.org_id}`
            : 'Create your workspace'
      }
      footer={footer}
    >
      {modeTabs}
      <h2 className="text-lg font-semibold text-slate-900">
        {step === 'verify' ? 'Verify email address' : 'Create your account'}
      </h2>

      {invitePreview && step === 'details' && (
        <p className="mt-2 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs text-indigo-900">
          You&apos;re creating an account to join <strong>{invitePreview.org_display_name || invitePreview.org_id}</strong> as{' '}
          <strong>{invitePreview.role}</strong>.
        </p>
      )}

      {info && (
        <p className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
          {info}
        </p>
      )}
      {error && (
        <p className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">
          {error}
        </p>
      )}

      {step === 'details' ? (
        <>
          <form onSubmit={handleCreateAccount} className="mt-5 space-y-4">
            <label className="block">
              <span className="text-sm font-medium text-slate-700">Your name</span>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                required
                autoComplete="name"
                autoFocus
                placeholder="First and last name"
                className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
              />
            </label>

            <label className="block">
              <span className="text-sm font-medium text-slate-700">Email</span>
              <input
                type="email"
                value={email}
                onChange={(e) => setEmail(e.target.value)}
                required
                readOnly={Boolean(invitePreview?.email)}
                autoComplete="email"
                placeholder="you@company.com"
                className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm text-slate-900 read-only:bg-slate-50 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
              />
            </label>

            {!invitePreview && (
              <div className="space-y-3">
                <fieldset>
                  <legend className="text-sm font-medium text-slate-700">Workspace type</legend>
                  <div className="mt-1.5 grid grid-cols-2 gap-2">
                    <button
                      type="button"
                      onClick={() => setWorkspaceType('personal')}
                      aria-pressed={workspaceType === 'personal'}
                      className={`rounded-lg border px-3 py-2 text-left text-sm transition ${
                        workspaceType === 'personal'
                          ? 'border-indigo-600 bg-indigo-50/70 font-medium text-indigo-900'
                          : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <span className="block">Personal</span>
                      <span className="block text-xs font-normal text-slate-500">Just for me</span>
                    </button>
                    <button
                      type="button"
                      onClick={() => setWorkspaceType('team')}
                      aria-pressed={workspaceType === 'team'}
                      className={`rounded-lg border px-3 py-2 text-left text-sm transition ${
                        workspaceType === 'team'
                          ? 'border-indigo-600 bg-indigo-50/70 font-medium text-indigo-900'
                          : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                      }`}
                    >
                      <span className="block">Company / Team</span>
                      <span className="block text-xs font-normal text-slate-500">Collaborate with others</span>
                    </button>
                  </div>
                </fieldset>

                {workspaceType === 'team' ? (
                  <label className="block">
                    <span className="text-sm font-medium text-slate-700">Company or team name</span>
                    <input
                      type="text"
                      value={companyName}
                      onChange={(e) => setCompanyName(e.target.value)}
                      required
                      maxLength={80}
                      placeholder="Acme Corp"
                      className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
                    />
                  </label>
                ) : (
                  <label className="block">
                    <span className="text-sm font-medium text-slate-700">
                      Workspace name <span className="font-normal text-slate-400">(optional)</span>
                    </span>
                    <input
                      type="text"
                      value={workspaceName}
                      onChange={(e) => setWorkspaceName(e.target.value)}
                      maxLength={80}
                      placeholder={workspacePlaceholder}
                      className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
                    />
                  </label>
                )}
              </div>
            )}

            <div>
              <label htmlFor="signup-password" className="block text-sm font-medium text-slate-700">
                Password
              </label>
              <div className="relative mt-1.5">
                <input
                  id="signup-password"
                  type={showPassword ? 'text' : 'password'}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  required
                  autoComplete="new-password"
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
              <PasswordRequirements password={password} policy={config.password_policy} />
            </div>

            <label className="block">
              <span className="text-sm font-medium text-slate-700">Re-enter password</span>
              <input
                type={showPassword ? 'text' : 'password'}
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
                autoComplete="new-password"
                className="mt-1.5 w-full rounded-lg border border-slate-300 px-3 py-2.5 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
              />
              {passwordsMismatch && (
                <span className="mt-1 block text-xs text-rose-600">Passwords do not match.</span>
              )}
            </label>

            <label className="flex items-start gap-2.5 text-xs text-slate-600">
              <input
                type="checkbox"
                checked={acceptTerms}
                onChange={(e) => {
                  const checked = e.target.checked
                  setAcceptTerms(checked)
                  if (checked && error.includes('Terms of Service')) {
                    setError('')
                  }
                }}
                required
                className="mt-0.5 h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
              />
              <span>
                I agree to the{' '}
                <Link to="/terms" className="font-medium text-indigo-600 hover:underline">
                  Terms of Service
                </Link>{' '}
                and{' '}
                <Link to="/privacy" className="font-medium text-indigo-600 hover:underline">
                  Privacy Policy
                </Link>
                .
              </span>
            </label>

            <TurnstileWidget siteKey={config.turnstile_site_key} onVerify={setTurnstileToken} resetKey={turnstileResetKey} />
            <Button type="submit" disabled={submitting} className="w-full py-2.5">
              {submitting ? 'Creating account…' : config.email_delivery_configured ? 'Verify email' : 'Create your account'}
            </Button>
          </form>

          <SocialProviderButtons
            providers={socialProviders}
            inviteToken={inviteToken}
            nextPath={nextPath}
            intent="signup"
            acceptTerms={acceptTerms}
            termsVersion={config.terms_version || '2026-12-25'}
            requireTerms={true}
            onTermsRequired={() =>
              setError('Please accept the Terms of Service and Privacy Policy to continue.')
            }
            dividerLabel="or sign up with"
          />
        </>
      ) : (
        <form onSubmit={handleVerifyOtp} className="mt-5 space-y-4">
          <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-sm">
            <span className="truncate font-medium text-slate-800">{email.trim()}</span>
            <button
              type="button"
              onClick={handleChangeEmail}
              className="ml-3 shrink-0 text-xs font-medium text-indigo-600 hover:underline"
            >
              Change email
            </button>
          </div>

          <label className="block">
            <span className="text-sm font-medium text-slate-700">Enter 6-digit code</span>
            <OtpInput id="signup-otp-code" value={otpCode} onChange={setOtpCode} disabled={submitting} autoFocus placeholder="123456" />
          </label>

          <Button type="submit" disabled={submitting} className="w-full py-2.5">
            {submitting ? 'Verifying…' : 'Create your account'}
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
    </AuthCardLayout>
  )
}

export default SignUpPage
