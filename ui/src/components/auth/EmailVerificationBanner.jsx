import { useState } from 'react'
import { Button } from '../ui/button'
import { OtpInput } from './OtpInput'
import { useAuth } from '../../context/AuthContext'
import { confirmEmailVerification, resendEmailVerification } from '../../studio/auth-api'

export const EmailVerificationBanner = () => {
  const { user, loadProfile } = useAuth()
  const [dismissed, setDismissed] = useState(false)
  const [showCodeInput, setShowCodeInput] = useState(false)
  const [code, setCode] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  if (!user || user.email_verified !== false || user.is_trial || dismissed) {
    return null
  }

  const handleResend = async () => {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const res = await resendEmailVerification()
      setMessage(res?.message || `Verification code sent to ${user.email}.`)
      setShowCodeInput(true)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not send verification code.')
    } finally {
      setBusy(false)
    }
  }

  const handleConfirm = async (event) => {
    event.preventDefault()
    if (code.trim().length !== 6) {
      setError('Enter the 6-digit verification code.')
      return
    }
    setBusy(true)
    setError('')
    try {
      await confirmEmailVerification(code.trim())
      await loadProfile()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid or expired verification code.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div
      role="status"
      className="border-b border-amber-200 bg-amber-50 px-4 py-2.5 text-sm text-amber-950"
    >
      <div className="mx-auto flex max-w-6xl flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-medium">Verify your email address</span>
          <span className="text-amber-900/90">
            Confirm <span className="font-mono text-xs">{user.email}</span> to secure your account.
          </span>
        </div>
        <div className="flex items-center gap-2">
          <Button type="button" size="sm" variant="outline" disabled={busy} onClick={handleResend}>
            {busy ? 'Sending…' : 'Resend verification code'}
          </Button>
          <button
            type="button"
            onClick={() => setDismissed(true)}
            aria-label="Dismiss email verification notice"
            className="rounded px-2 py-1 text-xs font-medium text-amber-900 hover:bg-amber-100"
          >
            Dismiss
          </button>
        </div>
      </div>

      {showCodeInput ? (
        <form
          onSubmit={handleConfirm}
          className="mx-auto mt-2 flex max-w-6xl flex-wrap items-center gap-2"
        >
          <div className="w-44">
            <OtpInput
              id="banner-email-verify-code"
              value={code}
              onChange={setCode}
              disabled={busy}
              autoFocus
              className="py-1 text-sm"
            />
          </div>
          <Button type="submit" size="sm" disabled={busy || code.length !== 6}>
            Verify email
          </Button>
        </form>
      ) : null}

      {message ? <p className="mx-auto mt-1 max-w-6xl text-xs text-emerald-800">{message}</p> : null}
      {error ? <p className="mx-auto mt-1 max-w-6xl text-xs text-rose-700">{error}</p> : null}
    </div>
  )
}
