import { useMemo, useState } from 'react'
import { Link, Navigate, useNavigate, useSearchParams } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { OtpInput } from '../components/auth/OtpInput'
import { useAuth } from '../context/AuthContext'
import { resolvePostLoginDestination } from '../lib/post-login-redirect'
import { buildQrSvgPath } from '../lib/qr-svg'
import { confirmMfa, setupMfa } from '../studio/auth-api'

const homeAfterMfa = (profile) => resolvePostLoginDestination(profile).path

const MfaEnrollmentPage = () => {
  const { user, isLoading, loadProfile, logout } = useAuth()
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const isVoluntary = searchParams.get('voluntary') === '1'
  const [secret, setSecret] = useState('')
  const [provisioningUri, setProvisioningUri] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [recoveryCodes, setRecoveryCodes] = useState(null)
  const [copied, setCopied] = useState(false)
  const [secretCopied, setSecretCopied] = useState(false)
  const [nextProfile, setNextProfile] = useState(null)

  const qrSvg = useMemo(() => {
    if (!provisioningUri) return null
    try {
      return buildQrSvgPath(provisioningUri)
    } catch {
      return null
    }
  }, [provisioningUri])

  if (!isLoading && user && user.mfa_enrolled && !recoveryCodes) {
    return <Navigate to={isVoluntary ? '/account/security' : homeAfterMfa(user)} replace />
  }

  if (!isLoading && user && !user.mfa_enrollment_required && !isVoluntary && !recoveryCodes) {
    return <Navigate to={homeAfterMfa(user)} replace />
  }

  const handleSetup = async () => {
    setBusy(true)
    setError('')
    try {
      const res = await setupMfa()
      setSecret(res.secret || '')
      setProvisioningUri(res.provisioning_uri || '')
      setSecretCopied(false)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'MFA setup failed.')
    } finally {
      setBusy(false)
    }
  }

  const handleConfirm = async (event) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    try {
      const res = await confirmMfa(code.trim())
      const profile = await loadProfile()
      if (Array.isArray(res?.recovery_codes) && res.recovery_codes.length > 0) {
        setRecoveryCodes(res.recovery_codes)
        setNextProfile(profile)
      } else {
        navigate(isVoluntary ? '/account/security' : homeAfterMfa(profile), { replace: true })
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid MFA code.')
    } finally {
      setBusy(false)
    }
  }

  const handleCopyCodes = async () => {
    if (!recoveryCodes) return
    try {
      await navigator.clipboard.writeText(recoveryCodes.join('\n'))
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  const handleCopySecret = async () => {
    if (!secret) return
    try {
      await navigator.clipboard.writeText(secret)
      setSecretCopied(true)
    } catch {
      setSecretCopied(false)
    }
  }

  if (recoveryCodes) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4 py-8">
        <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-8 shadow-sm space-y-4">
          <p className="text-xs font-semibold uppercase tracking-wide text-emerald-700">
            MFA enabled
          </p>
          <h1 className="text-xl font-semibold text-slate-900">Save your recovery codes</h1>
          <p className="text-sm text-slate-600">
            Store these one-time recovery codes in a password manager or safe place. They are shown
            only once. Each code can be used once if you lose your authenticator device.
          </p>
          <div className="grid grid-cols-2 gap-2 rounded-lg border border-slate-200 bg-slate-50 p-3 font-mono text-xs text-slate-800">
            {recoveryCodes.map((rc) => (
              <div key={rc} className="rounded bg-white px-2 py-1 text-center border border-slate-200">
                {rc}
              </div>
            ))}
          </div>
          <Button type="button" variant="outline" className="w-full" onClick={handleCopyCodes}>
            {copied ? 'Copied recovery codes' : 'Copy all recovery codes'}
          </Button>
          <Button
            type="button"
            className="w-full"
            onClick={() =>
              navigate(isVoluntary ? '/account/security' : homeAfterMfa(nextProfile || user), {
                replace: true,
              })
            }
          >
            I have saved my recovery codes — Continue
          </Button>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4 py-8">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-8 shadow-sm space-y-4">
        <h1 className="text-xl font-semibold text-slate-900">Set up multi-factor authentication</h1>
        <p className="text-sm text-slate-600">
          {isVoluntary
            ? 'Scan the QR code with your authenticator app (Google Authenticator, 1Password, Authy, etc.), then enter the 6-digit verification code.'
            : user?.is_platform_admin
              ? 'Platform administrator accounts require MFA. Scan the QR code with your authenticator app, then enter a 6-digit verification code.'
              : 'Your organization requires MFA. Scan the QR code with your authenticator app, then enter a 6-digit verification code.'}
        </p>

        {!secret ? (
          <Button type="button" className="w-full" disabled={busy} onClick={handleSetup}>
            {busy ? 'Generating…' : 'Generate setup QR code'}
          </Button>
        ) : null}

        {secret ? (
          <div className="space-y-3 rounded-lg border border-slate-200 bg-slate-50 p-4">
            {qrSvg ? (
              <div className="flex justify-center">
                <svg
                  role="img"
                  aria-label="Authenticator app QR code"
                  viewBox={qrSvg.viewBox}
                  className="h-48 w-48 rounded-lg border border-slate-200 bg-white p-2"
                  shapeRendering="crispEdges"
                >
                  <rect width="100%" height="100%" fill="#ffffff" />
                  <path d={qrSvg.path} fill="#0f172a" />
                </svg>
              </div>
            ) : null}
            <div className="space-y-1.5 text-xs text-slate-700">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-slate-800">Manual setup key</span>
                <button
                  type="button"
                  onClick={handleCopySecret}
                  className="font-medium text-indigo-600 hover:text-indigo-800 hover:underline"
                >
                  {secretCopied ? 'Copied' : 'Copy key'}
                </button>
              </div>
              <p className="break-all rounded border border-slate-200 bg-white px-2.5 py-1.5 font-mono text-xs text-slate-900">
                {secret}
              </p>
            </div>
          </div>
        ) : null}

        <form className="space-y-3" onSubmit={handleConfirm}>
          <div>
            <label htmlFor="mfa-enroll-otp" className="mb-1 block text-sm font-medium text-slate-700">
              Verification code
            </label>
            <OtpInput
              id="mfa-enroll-otp"
              value={code}
              onChange={setCode}
              disabled={busy || !secret}
              autoFocus={Boolean(secret)}
              ariaLabel="MFA verification code"
            />
          </div>
          {error ? (
            <p className="text-sm text-red-600" role="alert">
              {error}
            </p>
          ) : null}
          <Button type="submit" className="w-full" disabled={busy || !secret || code.length !== 6}>
            {busy ? 'Verifying…' : 'Confirm MFA'}
          </Button>
        </form>

        {isVoluntary ? (
          <Link
            to="/account/security"
            className="block w-full text-center text-sm text-slate-600 hover:underline"
          >
            Back to Account Security
          </Link>
        ) : (
          <button
            type="button"
            onClick={() => logout()}
            className="block w-full text-center text-sm text-slate-600 hover:underline"
          >
            Sign out
          </button>
        )}
      </div>
    </div>
  )
}

export default MfaEnrollmentPage
