import { APP_NAME } from '../lib/product-brand'
import { useEffect, useMemo, useRef, useState } from 'react'
import { Link, Navigate, useLocation, useSearchParams } from 'react-router-dom'
import AuthCardLayout from '../components/auth/AuthCardLayout'
import AuthModeTabs from '../components/auth/AuthModeTabs'
import SocialProviderButtons from '../components/auth/SocialProviderButtons'
import EmailOtpSignInForm from '../components/auth/EmailOtpSignInForm'
import { isPasskeySupported, signInWithPasskey } from '../studio/auth-hardening-api'
import { Button } from '../components/ui/button'
import { MfaChallengeField } from '../components/auth/MfaChallengeField'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { resolveApiUrl } from '../lib/api-base-url'
import { showBootstrapLogin } from '../lib/bootstrap-login'
import { getSsoStatus } from '../lib/org-admin-api'
import {
  buildInviteAcceptPath,
  buildSignUpWithInviteHref,
  getPendingInviteToken,
  savePendingInviteToken,
} from '../lib/pending-invite'
import { describeSocialError, describeSsoError, getPendingSignupState } from '../lib/auth-error-messages'
import { appendEmailParam } from '../lib/auth-mode-links'
import { resolvePostLoginDestination, resolveSignedInRedirect } from '../lib/post-login-redirect'
import { sanitizeInternalPath } from '../lib/safe-internal-path'
import { readWorkspaceOrgHint } from '../lib/workspace-sign-in-url'
import {
  AuthApiError,
  fetchAuthPublicConfig,
  fetchSocialProviders,
  fetchTrialStatus,
  lookupAuthIdentifier,
} from '../studio/auth-api'

const LoginPage = () => {
  const { login, startTrial, loadProfile, isAuthenticated, isLoading, user } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const location = useLocation()
  const [searchParams] = useSearchParams()
  const orgHint = useMemo(() => readWorkspaceOrgHint(searchParams), [searchParams])
  const initialEmail = useMemo(() => (searchParams.get('email') || '').trim(), [searchParams])
  const inviteParam = useMemo(() => (searchParams.get('invite') || '').trim(), [searchParams])
  const pendingInviteToken = inviteParam || getPendingInviteToken()
  const nextPath = useMemo(() => {
    const fromQuery = sanitizeInternalPath(searchParams.get('next') || '', '')
    if (fromQuery) return fromQuery
    return sanitizeInternalPath(location.state?.from || '', '')
  }, [searchParams, location.state])
  const pendingSignup = useMemo(() => getPendingSignupState(), [])

  const [step, setStep] = useState('email') // 'email' | 'password' | 'sso'
  const [email, setEmail] = useState(initialEmail)
  const [password, setPassword] = useState('')
  const [showPassword, setShowPassword] = useState(false)
  const [mfaCode, setMfaCode] = useState('')
  const [mfaStep, setMfaStep] = useState(false)
  const [useRecoveryCode, setUseRecoveryCode] = useState(false)
  const [keepSignedIn, setKeepSignedIn] = useState(false)
  const [lockoutSeconds, setLockoutSeconds] = useState(0)
  const mfaInputRef = useRef(null)

  useEffect(() => {
    if (lockoutSeconds <= 0) return undefined
    const id = window.setInterval(() => {
      setLockoutSeconds((prev) => (prev > 1 ? prev - 1 : 0))
    }, 1000)
    return () => window.clearInterval(id)
  }, [lockoutSeconds])

  useEffect(() => {
    if (mfaStep) {
      mfaInputRef.current?.focus()
    }
  }, [mfaStep, useRecoveryCode])
  const [discoveredSso, setDiscoveredSso] = useState(null)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [submitting, setSubmitting] = useState(false)

  const [selfSignupEnabled, setSelfSignupEnabled] = useState(true)
  const [turnstileSiteKey, setTurnstileSiteKey] = useState(null)
  const [emailOtpMode, setEmailOtpMode] = useState(false)
  const [passkeyBusy, setPasskeyBusy] = useState(false)
  const passkeySupported = useMemo(() => isPasskeySupported(), [])
  const [ssoEnabled, setSsoEnabled] = useState(false)
  const [trialEnabled, setTrialEnabled] = useState(false)
  const [trialStarting, setTrialStarting] = useState(false)
  const [signInOptionsError, setSignInOptionsError] = useState('')
  const [socialProviders, setSocialProviders] = useState([])

  useEffect(() => {
    if (inviteParam) {
      savePendingInviteToken(inviteParam)
    }
  }, [inviteParam])

  useEffect(() => {
    if (searchParams.get('reset') === '1' || location.state?.resetSuccess) {
      setNotice('Your password has been updated. Sign in with your new password.')
    }
    const socialError = searchParams.get('social_error')
    const socialProvider = searchParams.get('provider')
    const ssoError = searchParams.get('sso_error')
    if (ssoError) {
      setError(describeSsoError(ssoError))
    } else if (searchParams.get('reason') === 'trial_expired') {
      setError('Your trial session ended. Start the demo again, or sign in with your own account.')
    } else if (socialError) {
      setError(describeSocialError(socialError, socialProvider))
    }
  }, [searchParams, location.state])

  useEffect(() => {
    let cancelled = false
    fetchAuthPublicConfig()
      .then((cfg) => {
        if (!cancelled && cfg) {
          if (typeof cfg.self_signup_enabled === 'boolean') {
            setSelfSignupEnabled(cfg.self_signup_enabled)
          }
          setTurnstileSiteKey(cfg.turnstile_site_key || null)
        }
      })
      .catch(() => {})
    return () => {
      cancelled = true
    }
  }, [])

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
    if (pendingInviteToken && !user?.must_change_password && !user?.mfa_enrollment_required) {
      return <Navigate to={buildInviteAcceptPath(pendingInviteToken)} replace />
    }
    const redirectTo = resolveSignedInRedirect(user, location.state?.from, orgHint)
    return <Navigate to={redirectTo} replace />
  }

  const handleChangeEmail = () => {
    setStep('email')
    setPassword('')
    setMfaCode('')
    setMfaStep(false)
    setUseRecoveryCode(false)
    setDiscoveredSso(null)
    setError('')
  }

  const handleContinueEmail = async (event) => {
    event.preventDefault()
    const trimmed = email.trim()
    if (!trimmed || !trimmed.includes('@')) {
      setError('Enter a valid email address.')
      return
    }
    setError('')
    setSubmitting(true)
    try {
      const result = await lookupAuthIdentifier(trimmed)
      if (result?.next_step === 'sso' && result?.sso) {
        setDiscoveredSso(result.sso)
        setStep('sso')
        return
      }
      setDiscoveredSso(null)
      setStep('password')
    } catch (err) {
      const message = err instanceof Error ? err.message : 'Unable to continue right now.'
      if (message.includes('Too many') || message.includes('Rate limit exceeded')) {
        setError('Too many attempts. Wait a minute, then try again.')
      } else {
        setError(message)
      }
    } finally {
      setSubmitting(false)
    }
  }

  const handleSignIn = async (event) => {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      const profile = await login(email.trim(), password, mfaCode.trim(), { persist: keepSignedIn })
      const activeInvite = inviteParam || getPendingInviteToken()
      if (activeInvite && !profile?.must_change_password && !profile?.mfa_enrollment_required) {
        navigate(buildInviteAcceptPath(activeInvite), { replace: true })
        return
      }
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
        setError('Enter the 6-digit code from your authenticator app.')
        return
      }
      if (err instanceof AuthApiError && err.status === 429 && Number(err.extra?.retry_after_seconds) > 0) {
        setLockoutSeconds(Number(err.extra.retry_after_seconds))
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

  const forgotPasswordHref = email.trim()
    ? `/forgot-password?email=${encodeURIComponent(email.trim())}`
    : '/forgot-password'

  const signUpHref = appendEmailParam(
    pendingInviteToken ? buildSignUpWithInviteHref(pendingInviteToken) : '/signup',
    email,
  )
  const showSignUpPrompt = selfSignupEnabled && (step === 'email' || step === 'password')

  const footer = (
    <div className="space-y-4">
      {showSignUpPrompt && (
        <div className="space-y-3">
          <div className="relative flex items-center">
            <div className="flex-grow border-t border-slate-200" />
            <span className="mx-3 text-xs text-slate-500">New to {APP_NAME}?</span>
            <div className="flex-grow border-t border-slate-200" />
          </div>
          <Link
            to={signUpHref}
            className="flex w-full items-center justify-center rounded-lg border border-slate-300 bg-white px-4 py-2.5 text-sm font-medium text-slate-800 shadow-xs transition hover:bg-slate-50"
          >
            Create your account
          </Link>
        </div>
      )}
      <div className="flex flex-wrap items-center justify-center gap-x-4 gap-y-1 text-xs text-slate-500">
        {showBootstrapLogin && (
          <>
            <Link to="/login/vendor" className="hover:text-indigo-700 hover:underline">
              Vendor portal
            </Link>
            <Link to="/login/org" className="hover:text-indigo-700 hover:underline">
              Organization portal
            </Link>
          </>
        )}
      </div>
    </div>
  )

  return (
    <AuthCardLayout
      subtitle={orgHint ? `Sign in to ${orgHint}` : 'Sign in to your workspace'}
      footer={footer}
    >
      {selfSignupEnabled && <AuthModeTabs mode="signin" signUpHref={signUpHref} />}
      <h2 className="text-lg font-semibold text-slate-900">
        {step === 'sso' ? 'Single Sign-On' : mfaStep ? 'Two-step verification' : 'Sign in'}
      </h2>

      {notice && (
        <p className="mt-3 rounded-lg border border-emerald-200 bg-emerald-50 px-3 py-2 text-sm text-emerald-800" role="status">
          {notice}
        </p>
      )}
      {signInOptionsError && (
        <p className="mt-3 text-sm text-slate-700" role="status">
          {signInOptionsError}
        </p>
      )}
      {error && (
        <p className="mt-3 rounded-lg border border-rose-200 bg-rose-50 px-3 py-2 text-sm text-rose-700" role="alert">
          {error}
        </p>
      )}

      {step === 'email' && (
        <>
          <form onSubmit={handleContinueEmail} className="mt-5 space-y-4">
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
              {submitting ? 'Checking…' : 'Continue'}
            </Button>
          </form>

          {passkeySupported && (
            <div className="mt-3">
              <Button
                type="button"
                variant="outline"
                disabled={submitting || passkeyBusy}
                className="w-full py-2.5"
                onClick={async () => {
                  setError('')
                  setPasskeyBusy(true)
                  try {
                    await signInWithPasskey({ email: email.trim(), persist: keepSignedIn })
                    const profile = await loadProfile()
                    navigate(resolveSignedInRedirect(profile, nextPath), { replace: true })
                  } catch (err) {
                    setError(err instanceof Error ? err.message : 'Passkey sign-in failed.')
                  } finally {
                    setPasskeyBusy(false)
                  }
                }}
              >
                {passkeyBusy ? 'Waiting for passkey…' : 'Sign in with a passkey'}
              </Button>
            </div>
          )}

          {orgHint && ssoEnabled && (
            <div className="mt-4">
              <a
                href={resolveApiUrl(
                  `/api/auth/sso/${encodeURIComponent(orgHint)}/authorize${nextPath ? `?next=${encodeURIComponent(nextPath)}` : ''}`,
                )}
                className="flex w-full items-center justify-center rounded-lg border border-indigo-200 bg-indigo-50/70 px-4 py-2.5 text-sm font-medium text-indigo-800 transition hover:bg-indigo-100"
              >
                {searchParams.get('sso_error') ? 'Try SSO again' : 'Sign in with SSO'}
              </a>
            </div>
          )}

          {pendingSignup && (
            <p className="mt-4 rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-2 text-xs text-indigo-900">
              Finished signing up as <strong>{pendingSignup.email}</strong>?{' '}
              <Link
                to={`/signup?resume=1&email=${encodeURIComponent(pendingSignup.email)}`}
                className="font-semibold underline hover:text-indigo-700"
              >
                Verify your email
              </Link>
            </p>
          )}

          <SocialProviderButtons
            providers={socialProviders}
            inviteToken={pendingInviteToken}
            nextPath={nextPath}
            intent="login"
          />

          {trialEnabled && (
            <div className="mt-5 border-t border-slate-100 pt-4">
              <Button
                type="button"
                variant="outline"
                disabled={trialStarting}
                onClick={handleTrial}
                className="w-full"
              >
                {trialStarting ? 'Opening demo…' : 'Try the demo'}
              </Button>
            </div>
          )}
        </>
      )}

      {step === 'sso' && discoveredSso && (
        <div className="mt-4 space-y-4">
          <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-sm">
            <span className="truncate font-medium text-slate-800">{email.trim()}</span>
            <button
              type="button"
              onClick={handleChangeEmail}
              className="ml-3 shrink-0 text-xs font-medium text-indigo-600 hover:text-indigo-800 hover:underline"
            >
              Change
            </button>
          </div>
          <p className="text-sm text-slate-600">
            Your organization ({discoveredSso.org_id}) uses Single Sign-On.
          </p>
          <a
            href={resolveApiUrl(
              `${discoveredSso.authorize_url}${nextPath ? `?next=${encodeURIComponent(nextPath)}` : ''}`,
            )}
            className="flex w-full items-center justify-center rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white shadow-xs transition hover:bg-indigo-700"
          >
            Continue with SSO
          </a>
          {!discoveredSso.force_sso && (
            <button
              type="button"
              onClick={() => setStep('password')}
              className="w-full text-center text-xs font-medium text-slate-600 hover:text-slate-900 hover:underline"
            >
              Use password instead
            </button>
          )}
        </div>
      )}

      {step === 'password' && !emailOtpMode && (
        <form onSubmit={handleSignIn} className="mt-4 space-y-4">
          <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-sm">
            <span className="truncate font-medium text-slate-800">{email.trim()}</span>
            <button
              type="button"
              onClick={handleChangeEmail}
              className="ml-3 shrink-0 text-xs font-medium text-indigo-600 hover:text-indigo-800 hover:underline"
            >
              Change
            </button>
          </div>

          <div>
            <div className="flex items-center justify-between">
              <label htmlFor="login-password" className="text-sm font-medium text-slate-700">
                Password
              </label>
              <Link
                to={forgotPasswordHref}
                className="text-xs font-medium text-indigo-600 hover:text-indigo-800 hover:underline"
              >
                Forgot password?
              </Link>
            </div>
            <div className="relative mt-1.5">
              <input
                id="login-password"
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
                aria-label={showPassword ? 'Hide password' : 'Show password'}
                className="absolute inset-y-0 right-2 flex items-center px-2 text-xs font-medium text-slate-600 hover:text-slate-900"
              >
                {showPassword ? 'Hide' : 'Show'}
              </button>
            </div>
          </div>

          {mfaStep && (
            <MfaChallengeField
              id="login-mfa"
              value={mfaCode}
              onChange={setMfaCode}
              useRecoveryCode={useRecoveryCode}
              onToggleRecoveryCode={setUseRecoveryCode}
              disabled={submitting}
              inputRef={mfaInputRef}
            />
          )}

          <label className="flex items-center gap-2 text-xs text-slate-600">
            <input
              type="checkbox"
              checked={keepSignedIn}
              onChange={(e) => setKeepSignedIn(e.target.checked)}
              className="h-4 w-4 rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
            />
            <span>Keep me signed in on this device</span>
          </label>

          <Button type="submit" disabled={submitting || lockoutSeconds > 0} className="w-full py-2.5">
            {submitting ? 'Signing in…' : lockoutSeconds > 0 ? `Try again in ${lockoutSeconds}s` : 'Sign in'}
          </Button>

          <button
            type="button"
            onClick={() => {
              setError('')
              setEmailOtpMode(true)
            }}
            className="w-full text-center text-xs font-medium text-indigo-600 hover:underline"
          >
            Sign in with email code
          </button>
        </form>
      )}

      {step === 'password' && emailOtpMode && (
        <EmailOtpSignInForm
          email={email}
          turnstileSiteKey={turnstileSiteKey}
          keepSignedIn={keepSignedIn}
          onBackToPassword={() => {
            setEmailOtpMode(false)
            setError('')
          }}
          onChangeEmail={() => {
            setEmailOtpMode(false)
            handleChangeEmail()
          }}
          onSuccess={async () => {
            const profile = await loadProfile()
            navigate(resolveSignedInRedirect(profile, nextPath), { replace: true })
          }}
        />
      )}
    </AuthCardLayout>
  )
}

export default LoginPage
