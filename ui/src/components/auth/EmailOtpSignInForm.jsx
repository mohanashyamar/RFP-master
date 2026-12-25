import { useState } from 'react'
import { Button } from '../ui/button'
import { OtpInput } from './OtpInput'
import { MfaChallengeField } from './MfaChallengeField'
import TurnstileWidget from './TurnstileWidget'
import { requestEmailOtp, verifyEmailOtp } from '../../studio/auth-hardening-api'

export const EmailOtpSignInForm = ({
  email,
  turnstileSiteKey = null,
  keepSignedIn = true,
  onSuccess,
  onBackToPassword,
  onChangeEmail,
}) => {
  const [phase, setPhase] = useState('request') // 'request' | 'verify'
  const [code, setCode] = useState('')
  const [mfaRequired, setMfaRequired] = useState(false)
  const [mfaCode, setMfaCode] = useState('')
  const [useRecoveryCode, setUseRecoveryCode] = useState(false)
  const [turnstileToken, setTurnstileToken] = useState('')
  const [turnstileResetKey, setTurnstileResetKey] = useState(0)
  const [busy, setBusy] = useState(false)
  const [info, setInfo] = useState('')
  const [error, setError] = useState('')

  const handleRequestCode = async (event) => {
    event?.preventDefault?.()
    setError('')
    setInfo('')
    setBusy(true)
    try {
      const res = await requestEmailOtp({
        email: email.trim(),
        cfTurnstileToken: turnstileToken,
      })
      setPhase('verify')
      setInfo(
        res?.message ||
          'If an active account exists for this email, a 6-digit sign-in code has been sent.'
      )
    } catch (err) {
      setTurnstileResetKey((k) => k + 1)
      setError(err instanceof Error ? err.message : 'Unable to send sign-in code.')
    } finally {
      setBusy(false)
    }
  }

  const handleVerifyCode = async (event) => {
    event.preventDefault()
    setError('')
    setBusy(true)
    try {
      await verifyEmailOtp({
        email: email.trim(),
        code: code.trim(),
        mfaCode: mfaRequired ? mfaCode.trim() : '',
        persist: keepSignedIn,
      })
      await onSuccess?.()
    } catch (err) {
      if (err?.code === 'MFA_REQUIRED') {
        setMfaRequired(true)
        setError('')
      } else {
        setError(err instanceof Error ? err.message : 'Invalid or expired sign-in code.')
      }
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="mt-5 space-y-4">
      <div className="flex items-center justify-between rounded-lg bg-slate-50 px-3 py-2 text-sm">
        <span className="truncate font-medium text-slate-800">{email.trim()}</span>
        <button
          type="button"
          onClick={onChangeEmail}
          className="ml-3 shrink-0 text-xs font-medium text-indigo-600 hover:text-indigo-800 hover:underline"
        >
          Change
        </button>
      </div>

      {phase === 'request' ? (
        <form onSubmit={handleRequestCode} className="space-y-4">
          <p className="text-sm text-slate-600">
            We will send a one-time 6-digit sign-in code to your email address.
          </p>
          <TurnstileWidget
            siteKey={turnstileSiteKey}
            onVerify={setTurnstileToken}
            resetKey={turnstileResetKey}
          />
          {error ? <p role="alert" className="text-sm text-rose-700">{error}</p> : null}
          <Button type="submit" disabled={busy} className="w-full py-2.5">
            {busy ? 'Sending code…' : 'Send 6-digit sign-in code'}
          </Button>
        </form>
      ) : (
        <form onSubmit={handleVerifyCode} className="space-y-4">
          {info ? <p className="text-sm text-slate-600">{info}</p> : null}
          <label className="block">
            <span className="text-sm font-medium text-slate-700">6-digit sign-in code</span>
            <OtpInput
              id="login-email-otp"
              value={code}
              onChange={setCode}
              disabled={busy}
              autoFocus
            />
          </label>
          {mfaRequired ? (
            <MfaChallengeField
              id="login-otp-mfa"
              value={mfaCode}
              onChange={setMfaCode}
              useRecoveryCode={useRecoveryCode}
              onToggleRecoveryCode={setUseRecoveryCode}
              disabled={busy}
            />
          ) : null}
          {error ? <p role="alert" className="text-sm text-rose-700">{error}</p> : null}
          <Button type="submit" disabled={busy || code.length !== 6} className="w-full py-2.5">
            {busy ? 'Verifying…' : 'Verify & sign in'}
          </Button>
        </form>
      )}

      <button
        type="button"
        onClick={onBackToPassword}
        className="w-full text-center text-xs font-medium text-indigo-600 hover:underline"
      >
        Use password instead
      </button>
    </div>
  )
}

export default EmailOtpSignInForm
