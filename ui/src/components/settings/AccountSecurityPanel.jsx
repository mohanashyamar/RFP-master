import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { Button } from '../ui/button'
import { OtpInput } from '../auth/OtpInput'
import { useAuth } from '../../context/AuthContext'
import { resolveApiUrl } from '../../lib/api-base-url'
import {
  fetchLinkedSocialProviders,
  fetchSocialProviders,
  unlinkSocialProvider,
} from '../../studio/auth-api'
import {
  deleteMyAccount,
  deletePasskey,
  fetchPasskeys,
  isPasskeySupported,
  registerNewPasskey,
  requestAccountDeleteOtp,
  setLocalPassword,
} from '../../studio/auth-hardening-api'

const PROVIDER_META = [
  { id: 'google', label: 'Google' },
  { id: 'github', label: 'GitHub' },
  { id: 'microsoft', label: 'Microsoft' },
]

export const AccountSecurityPanel = ({ showSetPassword = true, showConnectedAccounts = true } = {}) => {
  const navigate = useNavigate()
  const { user, loadProfile, logout } = useAuth()
  const hasPassword = user?.has_password ?? user?.password_login_enabled !== false

  // Connected social accounts state
  const [linkedProviders, setLinkedProviders] = useState([])
  const [availableProviders, setAvailableProviders] = useState([])
  const [socialBusy, setSocialBusy] = useState('')
  const [socialError, setSocialError] = useState('')
  const [socialInfo, setSocialInfo] = useState('')

  // Passkeys state
  const [passkeys, setPasskeys] = useState([])
  const [passkeyName, setPasskeyName] = useState('')
  const [passkeyBusy, setPasskeyBusy] = useState(false)
  const [passkeyError, setPasskeyError] = useState('')
  const [passkeyInfo, setPasskeyInfo] = useState('')
  const passkeysSupported = isPasskeySupported()

  // Set password (for social-only / passkey-only users)
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [setPwBusy, setSetPwBusy] = useState(false)
  const [setPwError, setSetPwError] = useState('')
  const [setPwInfo, setSetPwInfo] = useState('')

  // Delete account modal state
  const [deleteOpen, setDeleteOpen] = useState(false)
  const [deletePhrase, setDeletePhrase] = useState('')
  const [deletePassword, setDeletePassword] = useState('')
  const [deleteOtp, setDeleteOtp] = useState('')
  const [deleteOtpSent, setDeleteOtpSent] = useState(false)
  const [deleteBusy, setDeleteBusy] = useState(false)
  const [deleteError, setDeleteError] = useState('')

  const refreshData = useCallback(async () => {
    try {
      const [linksRes, availRes, pkRes] = await Promise.all([
        fetchLinkedSocialProviders().catch(() => ({ providers: [] })),
        fetchSocialProviders().catch(() => ({ providers: [] })),
        fetchPasskeys().catch(() => ({ passkeys: [] })),
      ])
      setLinkedProviders(Array.isArray(linksRes?.providers) ? linksRes.providers : [])
      setAvailableProviders(Array.isArray(availRes?.providers) ? availRes.providers : [])
      setPasskeys(Array.isArray(pkRes?.passkeys) ? pkRes.passkeys : [])
    } catch {
      // keep existing state on transient error
    }
  }, [])

  useEffect(() => {
    refreshData()
  }, [refreshData])

  const totalSignInMethods =
    (hasPassword ? 1 : 0) + linkedProviders.length + passkeys.length

  const handleUnlinkSocial = async (providerId) => {
    setSocialError('')
    setSocialInfo('')
    setSocialBusy(providerId)
    try {
      await unlinkSocialProvider(providerId)
      await refreshData()
      setSocialInfo(`Disconnected ${providerId} from your account.`)
    } catch (err) {
      setSocialError(err instanceof Error ? err.message : 'Unable to disconnect provider.')
    } finally {
      setSocialBusy('')
    }
  }

  const handleConnectSocial = (providerId) => {
    const url = resolveApiUrl(
      `/api/auth/social/${encodeURIComponent(providerId)}/authorize?intent=login&return_to=${encodeURIComponent('/account/security')}`
    )
    window.location.assign(url)
  }

  const handleAddPasskey = async (event) => {
    event.preventDefault()
    setPasskeyError('')
    setPasskeyInfo('')
    setPasskeyBusy(true)
    try {
      await registerNewPasskey({ name: passkeyName || 'Passkey' })
      setPasskeyName('')
      await refreshData()
      setPasskeyInfo('Passkey registered. You can now use it to sign in without a password.')
    } catch (err) {
      setPasskeyError(err instanceof Error ? err.message : 'Could not register passkey.')
    } finally {
      setPasskeyBusy(false)
    }
  }

  const handleDeletePasskey = async (id) => {
    setPasskeyError('')
    setPasskeyInfo('')
    setPasskeyBusy(true)
    try {
      await deletePasskey(id)
      await refreshData()
      setPasskeyInfo('Passkey removed.')
    } catch (err) {
      setPasskeyError(err instanceof Error ? err.message : 'Could not remove passkey.')
    } finally {
      setPasskeyBusy(false)
    }
  }

  const handleSetPassword = async (event) => {
    event.preventDefault()
    setSetPwError('')
    setSetPwInfo('')
    if (newPassword !== confirmPassword) {
      setSetPwError('Passwords do not match.')
      return
    }
    setSetPwBusy(true)
    try {
      const res = await setLocalPassword({ newPassword })
      await loadProfile()
      setNewPassword('')
      setConfirmPassword('')
      setSetPwInfo(res?.message || 'Local password set.')
    } catch (err) {
      setSetPwError(err instanceof Error ? err.message : 'Unable to set password.')
    } finally {
      setSetPwBusy(false)
    }
  }

  const handleSendDeleteOtp = async () => {
    setDeleteError('')
    setDeleteBusy(true)
    try {
      await requestAccountDeleteOtp()
      setDeleteOtpSent(true)
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : 'Unable to send confirmation code.')
    } finally {
      setDeleteBusy(false)
    }
  }

  const handleConfirmDeleteAccount = async (event) => {
    event.preventDefault()
    setDeleteError('')
    if (deletePhrase.trim() !== 'DELETE') {
      setDeleteError('Type DELETE in all caps to confirm.')
      return
    }
    setDeleteBusy(true)
    try {
      await deleteMyAccount({
        confirmPhrase: deletePhrase.trim(),
        currentPassword: hasPassword ? deletePassword : '',
        otpCode: hasPassword ? '' : deleteOtp.trim(),
      })
      await logout?.().catch(() => {})
      navigate('/login', { replace: true })
    } catch (err) {
      setDeleteError(err instanceof Error ? err.message : 'Unable to delete account.')
    } finally {
      setDeleteBusy(false)
    }
  }

  const linkedMap = new Map(linkedProviders.map((item) => [item.provider, item]))
  const availableSet = new Set(availableProviders.map((item) => item.provider || item.id))

  return (
    <div className="space-y-6">
      {/* Connected Social Accounts */}
      {showConnectedAccounts ? (
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900">Connected accounts</h2>
          <p className="text-sm text-slate-600">
            Link or disconnect Google, GitHub, or Microsoft for one-click sign-in.
          </p>
        </div>
        <div className="divide-y divide-slate-100">
          {PROVIDER_META.map((prov) => {
            const linked = linkedMap.get(prov.id)
            const configured = availableSet.size === 0 || availableSet.has(prov.id)
            const isLastMethod = Boolean(linked) && totalSignInMethods <= 1
            return (
              <div key={prov.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                <div>
                  <p className="text-sm font-medium text-slate-900">{prov.label}</p>
                  <p className="text-xs text-slate-500">
                    {linked ? `Connected as ${linked.email || user?.email || prov.label}` : 'Not connected'}
                  </p>
                </div>
                {linked ? (
                  <Button
                    type="button"
                    variant="outline"
                    disabled={socialBusy === prov.id || isLastMethod}
                    title={
                      isLastMethod
                        ? 'Add a password, passkey, or another sign-in method before disconnecting.'
                        : undefined
                    }
                    onClick={() => handleUnlinkSocial(prov.id)}
                  >
                    {socialBusy === prov.id ? 'Disconnecting…' : 'Disconnect'}
                  </Button>
                ) : (
                  <Button
                    type="button"
                    variant="outline"
                    disabled={!configured}
                    onClick={() => handleConnectSocial(prov.id)}
                  >
                    {configured ? 'Connect' : 'Unavailable'}
                  </Button>
                )}
              </div>
            )
          })}
        </div>
        {socialError ? <p role="alert" className="text-sm text-rose-700">{socialError}</p> : null}
        {socialInfo ? <p className="text-sm text-emerald-700">{socialInfo}</p> : null}
      </section>
      ) : null}

      {/* Set Local Password (for social-only / passkey-only users) */}
      {showSetPassword && !hasPassword ? (
        <section className="rounded-xl border border-indigo-200 bg-white p-6 shadow-sm space-y-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Set a local password</h2>
            <p className="text-sm text-slate-600">
              Add a password so you can also sign in with your email and password, or safely disconnect social accounts.
            </p>
          </div>
          <form onSubmit={handleSetPassword} className="space-y-3 max-w-md">
            <div>
              <label htmlFor="set-local-pw" className="block text-sm font-medium text-slate-700">
                New password
              </label>
              <input
                id="set-local-pw"
                type="password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                required
                autoComplete="new-password"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label htmlFor="set-local-pw-confirm" className="block text-sm font-medium text-slate-700">
                Confirm password
              </label>
              <input
                id="set-local-pw-confirm"
                type="password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                required
                autoComplete="new-password"
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <Button type="submit" disabled={setPwBusy}>
              {setPwBusy ? 'Saving…' : 'Set password'}
            </Button>
          </form>
          {setPwError ? <p role="alert" className="text-sm text-rose-700">{setPwError}</p> : null}
          {setPwInfo ? <p className="text-sm text-emerald-700">{setPwInfo}</p> : null}
        </section>
      ) : null}

      {/* Passkeys (WebAuthn / FIDO2) */}
      <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
        <div>
          <h2 className="text-base font-semibold text-slate-900">Passkeys</h2>
          <p className="text-sm text-slate-600">
            Sign in faster and more securely with Face ID, Touch ID, Windows Hello, or a hardware security key.
          </p>
        </div>

        {passkeys.length > 0 ? (
          <ul className="divide-y divide-slate-100">
            {passkeys.map((pk) => {
              const isLastMethod = totalSignInMethods <= 1
              return (
                <li key={pk.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                  <div>
                    <p className="text-sm font-medium text-slate-900">{pk.name || 'Passkey'}</p>
                    <p className="text-xs text-slate-500">
                      Added {pk.created_at ? new Date(pk.created_at).toLocaleDateString() : 'recently'}
                      {pk.last_used_at
                        ? ` · Last used ${new Date(pk.last_used_at).toLocaleDateString()}`
                        : ''}
                    </p>
                  </div>
                  <Button
                    type="button"
                    variant="outline"
                    disabled={passkeyBusy || isLastMethod}
                    onClick={() => handleDeletePasskey(pk.id)}
                  >
                    Remove
                  </Button>
                </li>
              )
            })}
          </ul>
        ) : (
          <p className="text-sm text-slate-500">No passkeys registered yet.</p>
        )}

        {passkeysSupported ? (
          <form onSubmit={handleAddPasskey} className="flex flex-wrap items-end gap-2">
            <div className="flex-1 min-w-[200px]">
              <label htmlFor="passkey-label" className="block text-xs font-medium text-slate-700">
                Passkey label (optional)
              </label>
              <input
                id="passkey-label"
                type="text"
                value={passkeyName}
                onChange={(e) => setPasskeyName(e.target.value)}
                placeholder="e.g. MacBook Touch ID"
                maxLength={100}
                className="mt-1 w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <Button type="submit" disabled={passkeyBusy}>
              {passkeyBusy ? 'Registering…' : 'Add a passkey'}
            </Button>
          </form>
        ) : (
          <p className="text-xs text-slate-500">
            This browser does not support WebAuthn passkeys.
          </p>
        )}

        {passkeyError ? <p role="alert" className="text-sm text-rose-700">{passkeyError}</p> : null}
        {passkeyInfo ? <p className="text-sm text-emerald-700">{passkeyInfo}</p> : null}
      </section>

      {/* Danger Zone: Self-Service Account Deletion */}
      <section className="rounded-xl border border-rose-200 bg-white p-6 shadow-sm space-y-4">
        <div>
          <h2 className="text-base font-semibold text-rose-700">Delete account</h2>
          <p className="text-sm text-slate-600">
            Permanently deactivate your account, revoke all active sessions, and remove connected sign-in methods.
          </p>
        </div>

        {!deleteOpen ? (
          <Button
            type="button"
            variant="outline"
            className="border-rose-300 text-rose-700 hover:bg-rose-50"
            onClick={() => setDeleteOpen(true)}
          >
            Delete my account
          </Button>
        ) : (
          <form onSubmit={handleConfirmDeleteAccount} className="space-y-4 max-w-md rounded-lg bg-rose-50/60 p-4 border border-rose-200">
            <p className="text-sm font-medium text-rose-900">
              This action is permanent and cannot be undone.
            </p>
            {hasPassword ? (
              <div>
                <label htmlFor="delete-current-pw" className="block text-sm font-medium text-slate-700">
                  Current password
                </label>
                <input
                  id="delete-current-pw"
                  type="password"
                  value={deletePassword}
                  onChange={(e) => setDeletePassword(e.target.value)}
                  required
                  className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
                />
              </div>
            ) : (
              <div className="space-y-2">
                {!deleteOtpSent ? (
                  <Button type="button" variant="outline" disabled={deleteBusy} onClick={handleSendDeleteOtp}>
                    {deleteBusy ? 'Sending code…' : 'Send confirmation code to email'}
                  </Button>
                ) : (
                  <div>
                    <span className="block text-sm font-medium text-slate-700">
                      6-digit email confirmation code
                    </span>
                    <OtpInput
                      id="delete-account-otp"
                      value={deleteOtp}
                      onChange={setDeleteOtp}
                      disabled={deleteBusy}
                    />
                  </div>
                )}
              </div>
            )}

            <div>
              <label htmlFor="delete-confirm-phrase" className="block text-sm font-medium text-slate-700">
                Type <span className="font-mono font-semibold">DELETE</span> to confirm
              </label>
              <input
                id="delete-confirm-phrase"
                type="text"
                value={deletePhrase}
                onChange={(e) => setDeletePhrase(e.target.value)}
                required
                placeholder="DELETE"
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm"
              />
            </div>

            {deleteError ? <p role="alert" className="text-sm text-rose-700">{deleteError}</p> : null}

            <div className="flex items-center gap-2">
              <Button
                type="submit"
                disabled={deleteBusy || deletePhrase.trim() !== 'DELETE'}
                className="bg-rose-600 text-white hover:bg-rose-700"
              >
                {deleteBusy ? 'Deleting…' : 'Permanently delete account'}
              </Button>
              <Button
                type="button"
                variant="outline"
                disabled={deleteBusy}
                onClick={() => {
                  setDeleteOpen(false)
                  setDeletePhrase('')
                  setDeletePassword('')
                  setDeleteOtp('')
                  setDeleteError('')
                }}
              >
                Cancel
              </Button>
            </div>
          </form>
        )}
      </section>
    </div>
  )
}

export default AccountSecurityPanel
