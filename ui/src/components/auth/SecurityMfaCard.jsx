import PropTypes from 'prop-types'
import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '../ui/button'
import { disableMfa, fetchMfaStatus, regenerateMfaRecoveryCodes } from '../../studio/auth-api'

export const SecurityMfaCard = ({ hasPassword, onChanged }) => {
  const [status, setStatus] = useState(null)
  const [loading, setLoading] = useState(true)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [info, setInfo] = useState('')
  const [newCodes, setNewCodes] = useState(null)
  const [copied, setCopied] = useState(false)
  const [showDisable, setShowDisable] = useState(false)
  const [confirmPassword, setConfirmPassword] = useState('')
  const [confirmMfaCode, setConfirmMfaCode] = useState('')

  const load = async () => {
    setLoading(true)
    try {
      const res = await fetchMfaStatus()
      setStatus(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Unable to load MFA status.')
    } finally {
      setLoading(false)
    }
  }

  useEffect(() => {
    load()
  }, [])

  const handleRegenerate = async () => {
    setBusy(true)
    setError('')
    setInfo('')
    try {
      const res = await regenerateMfaRecoveryCodes()
      setNewCodes(res.recovery_codes || [])
      setCopied(false)
      setInfo('New recovery codes generated. Save them now — previous codes no longer work.')
      await load()
      if (onChanged) await onChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not regenerate recovery codes.')
    } finally {
      setBusy(false)
    }
  }

  const handleDisable = async (event) => {
    event.preventDefault()
    setBusy(true)
    setError('')
    setInfo('')
    try {
      await disableMfa({
        currentPassword: confirmPassword,
        mfaCode: confirmMfaCode,
      })
      setShowDisable(false)
      setConfirmPassword('')
      setConfirmMfaCode('')
      setNewCodes(null)
      setInfo('Multi-factor authentication has been disabled.')
      await load()
      if (onChanged) await onChanged()
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not disable MFA.')
    } finally {
      setBusy(false)
    }
  }

  const handleCopy = async () => {
    if (!newCodes?.length) return
    try {
      await navigator.clipboard.writeText(newCodes.join('\n'))
      setCopied(true)
    } catch {
      setCopied(false)
    }
  }

  const remaining = status?.recovery_codes_remaining ?? 0

  return (
    <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h2 className="text-base font-semibold text-slate-900">Two-factor authentication (MFA)</h2>
          <p className="text-sm text-slate-600">
            Protect your account with an authenticator app and one-time recovery codes.
          </p>
        </div>
        {!loading && status ? (
          <span
            className={`rounded-full px-2.5 py-0.5 text-xs font-medium ${
              status.enrolled
                ? 'bg-emerald-50 text-emerald-700 border border-emerald-200'
                : 'bg-slate-100 text-slate-700 border border-slate-200'
            }`}
          >
            {status.enrolled ? 'Enabled' : 'Not enabled'}
          </span>
        ) : null}
      </div>

      {loading ? <p className="text-sm text-slate-500">Loading MFA status…</p> : null}

      {!loading && status?.enrolled ? (
        <div className="space-y-3">
          <p className="text-sm text-slate-700">
            Unused recovery codes remaining:{' '}
            <span className={remaining <= 2 ? 'font-semibold text-amber-700' : 'font-semibold text-slate-900'}>
              {remaining}
            </span>
          </p>
          {remaining <= 2 ? (
            <div className="rounded-lg border border-amber-200 bg-amber-50 px-3 py-2 text-xs text-amber-900">
              You have {remaining} recovery code{remaining === 1 ? '' : 's'} left. Regenerate a fresh
              set so you do not get locked out if you lose your authenticator device.
            </div>
          ) : null}

          <div className="flex flex-wrap gap-2">
            <Button type="button" variant="outline" size="sm" disabled={busy} onClick={handleRegenerate}>
              {busy ? 'Working…' : 'Regenerate recovery codes'}
            </Button>
            {!status.enrollment_required ? (
              <Button
                type="button"
                variant="outline"
                size="sm"
                disabled={busy}
                onClick={() => setShowDisable((v) => !v)}
              >
                {showDisable ? 'Cancel disable' : 'Disable MFA'}
              </Button>
            ) : (
              <span className="self-center text-xs text-slate-500">
                Required by your organization or role.
              </span>
            )}
          </div>

          {showDisable ? (
            <form onSubmit={handleDisable} className="rounded-lg border border-slate-200 bg-slate-50 p-4 space-y-3">
              <p className="text-xs font-medium text-slate-700">
                Confirm disabling MFA with {hasPassword ? 'your current password or an authenticator code' : 'an authenticator code'}:
              </p>
              {hasPassword ? (
                <input
                  type="password"
                  value={confirmPassword}
                  onChange={(e) => setConfirmPassword(e.target.value)}
                  placeholder="Current password"
                  className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              ) : null}
              <input
                type="text"
                value={confirmMfaCode}
                onChange={(e) => setConfirmMfaCode(e.target.value)}
                placeholder="Or 6-digit authenticator / recovery code"
                className="w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-mono"
              />
              <Button type="submit" size="sm" disabled={busy || (!confirmPassword && !confirmMfaCode)}>
                Confirm disable MFA
              </Button>
            </form>
          ) : null}

          {newCodes ? (
            <div className="space-y-2 rounded-lg border border-slate-200 bg-slate-50 p-4">
              <div className="grid grid-cols-2 gap-2 font-mono text-xs text-slate-800">
                {newCodes.map((rc) => (
                  <div key={rc} className="rounded border border-slate-200 bg-white px-2 py-1 text-center">
                    {rc}
                  </div>
                ))}
              </div>
              <Button type="button" variant="outline" size="sm" onClick={handleCopy}>
                {copied ? 'Copied recovery codes' : 'Copy all recovery codes'}
              </Button>
            </div>
          ) : null}
        </div>
      ) : null}

      {!loading && status && !status.enrolled ? (
        <div>
          <Link
            to="/enroll-mfa?voluntary=1"
            className="inline-flex items-center rounded-lg bg-indigo-600 px-3.5 py-2 text-sm font-medium text-white hover:bg-indigo-700"
          >
            Set up authenticator app
          </Link>
        </div>
      ) : null}

      {info ? <p className="text-sm text-emerald-700">{info}</p> : null}
      {error ? <p role="alert" className="text-sm text-rose-700">{error}</p> : null}
    </section>
  )
}

SecurityMfaCard.propTypes = {
  hasPassword: PropTypes.bool,
  onChanged: PropTypes.func,
}
