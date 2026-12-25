import { useState } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { OtpInput } from '../components/auth/OtpInput'
import { SecurityMfaCard } from '../components/auth/SecurityMfaCard'
import { SecuritySessionsCard } from '../components/auth/SecuritySessionsCard'
import { AccountSecurityPanel } from '../components/settings/AccountSecurityPanel'
import { useAuth } from '../context/AuthContext'
import { resolvePostLoginDestination } from '../lib/post-login-redirect'
import {
  changePassword,
  confirmEmailChange,
  requestEmailChange,
} from '../studio/auth-api'

const AccountSecurityPage = () => {
  const { user, loadProfile } = useAuth()
  const hasPassword = user?.password_login_enabled !== false
  const homePath = resolvePostLoginDestination(user).path

  // Password form state
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [pwBusy, setPwBusy] = useState(false)
  const [pwError, setPwError] = useState('')
  const [pwInfo, setPwInfo] = useState('')

  // Change email form state
  const [newEmail, setNewEmail] = useState('')
  const [emailPassword, setEmailPassword] = useState('')
  const [emailCode, setEmailCode] = useState('')
  const [emailStep, setEmailStep] = useState('request') // 'request' | 'confirm'
  const [emailBusy, setEmailBusy] = useState(false)
  const [emailError, setEmailError] = useState('')
  const [emailInfo, setEmailInfo] = useState('')

  const handlePasswordSubmit = async (event) => {
    event.preventDefault()
    setPwError('')
    setPwInfo('')
    if (newPassword !== confirmPassword) {
      setPwError('New passwords do not match.')
      return
    }
    if (newPassword.length < 8) {
      setPwError('New password must be at least 8 characters.')
      return
    }
    setPwBusy(true)
    try {
      await changePassword(hasPassword ? currentPassword : '', newPassword)
      await loadProfile()
      setCurrentPassword('')
      setNewPassword('')
      setConfirmPassword('')
      setPwInfo(
        hasPassword
          ? 'Password updated. All other sessions have been signed out.'
          : 'Local password set. You can now sign in with your email and password.'
      )
    } catch (err) {
      setPwError(err instanceof Error ? err.message : 'Unable to update password.')
    } finally {
      setPwBusy(false)
    }
  }

  const handleRequestEmailChange = async (event) => {
    event.preventDefault()
    setEmailError('')
    setEmailInfo('')
    setEmailBusy(true)
    try {
      const res = await requestEmailChange({
        newEmail: newEmail.trim(),
        currentPassword: hasPassword ? emailPassword : '',
      })
      setEmailStep('confirm')
      setEmailInfo(res?.message || `Verification code sent to ${newEmail.trim()}.`)
    } catch (err) {
      setEmailError(err instanceof Error ? err.message : 'Could not start email change.')
    } finally {
      setEmailBusy(false)
    }
  }

  const handleConfirmEmailChange = async (event) => {
    event.preventDefault()
    setEmailError('')
    setEmailInfo('')
    setEmailBusy(true)
    try {
      await confirmEmailChange({ newEmail: newEmail.trim(), code: emailCode.trim() })
      await loadProfile()
      setEmailStep('request')
      setNewEmail('')
      setEmailPassword('')
      setEmailCode('')
      setEmailInfo('Your email address has been updated and other sessions were signed out.')
    } catch (err) {
      setEmailError(err instanceof Error ? err.message : 'Invalid or expired verification code.')
    } finally {
      setEmailBusy(false)
    }
  }

  return (
    <div className="min-h-screen bg-slate-50 px-4 py-8">
      <div className="mx-auto max-w-3xl space-y-6">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-indigo-600">Account</p>
            <h1 className="text-2xl font-semibold text-slate-900">Account Security</h1>
            <p className="text-sm text-slate-600">
              Manage your password, email address, two-factor authentication, linked accounts, and active sessions.
            </p>
          </div>
          <Link
            to={homePath}
            className="rounded-lg border border-slate-300 bg-white px-3 py-1.5 text-sm font-medium text-slate-700 hover:bg-slate-50"
          >
            Back to workspace
          </Link>
        </div>

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">
              {hasPassword ? 'Change password' : 'Set a local password'}
            </h2>
            <p className="text-sm text-slate-600">
              {hasPassword
                ? 'Choose a strong password. Changing it signs out your other devices.'
                : 'Your account currently uses social or SSO sign-in. You can add a local password unless your organization requires SSO.'}
            </p>
          </div>

          <form onSubmit={handlePasswordSubmit} className="space-y-3 max-w-md">
            {hasPassword ? (
              <div>
                <label htmlFor="sec-cur-pw" className="block text-sm font-medium text-slate-700 mb-1">
                  Current password
                </label>
                <input
                  id="sec-cur-pw"
                  type="password"
                  required
                  autoComplete="current-password"
                  value={currentPassword}
                  onChange={(e) => setCurrentPassword(e.target.value)}
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
            ) : null}
            <div>
              <label htmlFor="sec-new-pw" className="block text-sm font-medium text-slate-700 mb-1">
                New password
              </label>
              <input
                id="sec-new-pw"
                type="password"
                required
                minLength={8}
                autoComplete="new-password"
                value={newPassword}
                onChange={(e) => setNewPassword(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            <div>
              <label htmlFor="sec-confirm-pw" className="block text-sm font-medium text-slate-700 mb-1">
                Confirm new password
              </label>
              <input
                id="sec-confirm-pw"
                type="password"
                required
                minLength={8}
                autoComplete="new-password"
                value={confirmPassword}
                onChange={(e) => setConfirmPassword(e.target.value)}
                className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
              />
            </div>
            {pwError ? <p role="alert" className="text-sm text-rose-700">{pwError}</p> : null}
            {pwInfo ? <p className="text-sm text-emerald-700">{pwInfo}</p> : null}
            <Button type="submit" disabled={pwBusy}>
              {pwBusy ? 'Saving…' : hasPassword ? 'Update password' : 'Set password'}
            </Button>
          </form>
        </section>

        <section className="rounded-xl border border-slate-200 bg-white p-6 shadow-sm space-y-4">
          <div>
            <h2 className="text-base font-semibold text-slate-900">Email address</h2>
            <p className="text-sm text-slate-600">
              Current email: <span className="font-medium text-slate-900">{user?.email}</span>
              {user?.email_verified === false ? (
                <span className="ml-2 rounded-full bg-amber-50 px-2 py-0.5 text-xs font-medium text-amber-800 border border-amber-200">
                  Unverified
                </span>
              ) : null}
            </p>
          </div>

          {emailStep === 'request' ? (
            <form onSubmit={handleRequestEmailChange} className="space-y-3 max-w-md">
              <div>
                <label htmlFor="sec-new-email" className="block text-sm font-medium text-slate-700 mb-1">
                  New email address
                </label>
                <input
                  id="sec-new-email"
                  type="email"
                  required
                  value={newEmail}
                  onChange={(e) => setNewEmail(e.target.value)}
                  placeholder="new.name@company.com"
                  className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                />
              </div>
              {hasPassword ? (
                <div>
                  <label htmlFor="sec-email-pw" className="block text-sm font-medium text-slate-700 mb-1">
                    Current password
                  </label>
                  <input
                    id="sec-email-pw"
                    type="password"
                    required
                    autoComplete="current-password"
                    value={emailPassword}
                    onChange={(e) => setEmailPassword(e.target.value)}
                    className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
                  />
                </div>
              ) : null}
              <Button type="submit" variant="outline" disabled={emailBusy}>
                {emailBusy ? 'Sending code…' : 'Send verification code'}
              </Button>
            </form>
          ) : (
            <form onSubmit={handleConfirmEmailChange} className="space-y-3 max-w-md">
              <p className="text-sm text-slate-600">
                Enter the 6-digit code sent to <span className="font-medium">{newEmail}</span>:
              </p>
              <OtpInput
                id="sec-email-otp"
                value={emailCode}
                onChange={setEmailCode}
                disabled={emailBusy}
                autoFocus
              />
              <div className="flex items-center gap-2">
                <Button type="submit" disabled={emailBusy || emailCode.length !== 6}>
                  {emailBusy ? 'Confirming…' : 'Confirm email change'}
                </Button>
                <Button
                  type="button"
                  variant="outline"
                  disabled={emailBusy}
                  onClick={() => {
                    setEmailStep('request')
                    setEmailCode('')
                  }}
                >
                  Cancel
                </Button>
              </div>
            </form>
          )}

          {emailError ? <p role="alert" className="text-sm text-rose-700">{emailError}</p> : null}
          {emailInfo ? <p className="text-sm text-emerald-700">{emailInfo}</p> : null}
        </section>

        <SecurityMfaCard hasPassword={hasPassword} onChanged={loadProfile} />
        <AccountSecurityPanel showSetPassword={false} showConnectedAccounts={false} />
        <SecuritySessionsCard />
      </div>
    </div>
  )
}

export default AccountSecurityPage
