import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { useAuth } from '../context/AuthContext'
import { resolvePostLoginDestination } from '../lib/post-login-redirect'
import { confirmMfa, setupMfa } from '../studio/auth-api'

const homeAfterMfa = (profile) => resolvePostLoginDestination(profile).path

const MfaEnrollmentPage = () => {
  const { user, isLoading, loadProfile, logout } = useAuth()
  const navigate = useNavigate()
  const [secret, setSecret] = useState('')
  const [provisioningUri, setProvisioningUri] = useState('')
  const [code, setCode] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  if (!isLoading && user && !user.mfa_enrollment_required) {
    return <Navigate to={homeAfterMfa(user)} replace />
  }

  const handleSetup = async () => {
    setBusy(true)
    setError('')
    try {
      const res = await setupMfa()
      setSecret(res.secret || '')
      setProvisioningUri(res.provisioning_uri || '')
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
      await confirmMfa(code.trim())
      const profile = await loadProfile()
      navigate(homeAfterMfa(profile), { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Invalid MFA code.')
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-8 shadow-sm space-y-4">
        <h1 className="text-xl font-semibold text-slate-900">Set up multi-factor authentication</h1>
        <p className="text-sm text-slate-600">
          Your organization requires MFA. Add this account to your authenticator app, then enter a
          verification code.
        </p>
        {!secret && (
          <Button type="button" className="w-full" disabled={busy} onClick={handleSetup}>
            Generate setup key
          </Button>
        )}
        {secret && (
          <div className="text-xs text-slate-600 space-y-2 bg-slate-50 border border-slate-200 rounded-lg p-3">
            <p>
              <span className="font-medium">Secret:</span> {secret}
            </p>
            {provisioningUri && (
              <p className="break-all">
                <span className="font-medium">URI:</span> {provisioningUri}
              </p>
            )}
          </div>
        )}
        <form className="space-y-3" onSubmit={handleConfirm}>
          <label className="block text-sm font-medium text-slate-700">
            <span className="block">Verification code</span>
            <input
              type="text"
              inputMode="numeric"
              autoComplete="one-time-code"
              required
              minLength={6}
              maxLength={8}
              value={code}
              onChange={(e) => setCode(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm"
              aria-label="MFA verification code"
            />
          </label>
          {error && (
            <p className="text-sm text-red-600" role="alert">
              {error}
            </p>
          )}
          <Button type="submit" className="w-full" disabled={busy || !secret}>
            Confirm MFA
          </Button>
        </form>
        <button
          type="button"
          onClick={() => logout()}
          className="block w-full text-center text-sm text-slate-600 hover:underline"
        >
          Sign out
        </button>
      </div>
    </div>
  )
}

export default MfaEnrollmentPage
