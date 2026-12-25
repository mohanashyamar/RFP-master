import { useState } from 'react'
import { Navigate, useNavigate } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { useAuth } from '../context/AuthContext'
import { resolvePostLoginDestination } from '../lib/post-login-redirect'

const homeAfterChange = (profile) => resolvePostLoginDestination(profile).path

const FIRST_RUN_STEPS = [
  {
    title: '1. Complete multi-factor authentication',
    detail: 'Enroll an authenticator app and save your one-time recovery codes.',
  },
  {
    title: '2. Create or open your first organization',
    detail: 'Set up a tenant workspace and verify its knowledge-base configuration.',
  },
  {
    title: '3. Invite the first organization administrator',
    detail: 'Generate a single-use invitation link and share it securely with the org admin.',
  },
  {
    title: '4. Configure SSO and review trial access',
    detail: 'Set up OIDC/SAML presets for enterprise sign-in and confirm whether demo trial login should stay enabled.',
  },
]

const ChangePasswordPage = () => {
  const { changePassword, logout, user, isLoading } = useAuth()
  const navigate = useNavigate()
  const [currentPassword, setCurrentPassword] = useState('')
  const [newPassword, setNewPassword] = useState('')
  const [confirmPassword, setConfirmPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)
  const [completedProfile, setCompletedProfile] = useState(null)

  if (!isLoading && user && !user.must_change_password && !completedProfile) {
    return <Navigate to={homeAfterChange(user)} replace />
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    if (newPassword.length < 8) {
      setError('New password must be at least 8 characters (15 characters required without MFA).')
      return
    }
    if (newPassword !== confirmPassword) {
      setError('New passwords do not match.')
      return
    }
    setSubmitting(true)
    try {
      const profile = await changePassword(currentPassword, newPassword)
      if (profile?.is_platform_admin) {
        setCompletedProfile(profile)
      } else {
        navigate(homeAfterChange(profile), { replace: true })
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Password change failed.')
    } finally {
      setSubmitting(false)
    }
  }

  if (completedProfile) {
    const nextPath = homeAfterChange(completedProfile)
    const needsMfa = Boolean(completedProfile.mfa_enrollment_required)
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4 py-8">
        <div className="w-full max-w-lg rounded-xl border border-slate-200 bg-white p-8 shadow-sm space-y-5">
          <div>
            <p className="text-xs font-semibold uppercase tracking-wide text-indigo-600">
              Password updated
            </p>
            <h1 className="mt-1 text-xl font-semibold text-slate-900">
              Platform admin first-run checklist
            </h1>
            <p className="mt-1 text-sm text-slate-600">
              Your password has been changed and all other active sessions were signed out.
              Here are your recommended next steps to get the platform ready:
            </p>
          </div>
          <ol className="space-y-3">
            {FIRST_RUN_STEPS.map((step) => (
              <li
                key={step.title}
                className="rounded-lg border border-slate-200 bg-slate-50 px-4 py-3"
              >
                <p className="text-sm font-medium text-slate-900">{step.title}</p>
                <p className="mt-0.5 text-xs text-slate-600">{step.detail}</p>
              </li>
            ))}
          </ol>
          <Button
            type="button"
            className="w-full"
            onClick={() => navigate(nextPath, { replace: true })}
          >
            {needsMfa ? 'Continue to MFA setup' : 'Continue to dashboard'}
          </Button>
        </div>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">Change your password</h1>
        <p className="mt-1 text-sm text-slate-600">
          Set a new passphrase before continuing. Changing your password will sign out all other
          active devices.
        </p>
        <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
          <label className="block text-sm font-medium text-slate-700">
            <span className="block">Current password</span>
            <input
              type="password"
              autoComplete="current-password"
              required
              value={currentPassword}
              onChange={(e) => setCurrentPassword(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-600"
              aria-label="Current password"
            />
          </label>
          <label className="block text-sm font-medium text-slate-700">
            <span className="block">New password</span>
            <input
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={newPassword}
              onChange={(e) => setNewPassword(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-600"
              aria-label="New password"
            />
            <span className="mt-1 block text-xs font-normal text-slate-500">
              Use a memorable passphrase of at least 15 characters (8 characters minimum when MFA is required).
            </span>
          </label>
          <label className="block text-sm font-medium text-slate-700">
            <span className="block">Confirm new password</span>
            <input
              type="password"
              autoComplete="new-password"
              required
              minLength={8}
              value={confirmPassword}
              onChange={(e) => setConfirmPassword(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-600"
              aria-label="Confirm new password"
            />
          </label>
          {error && (
            <p className="text-sm text-red-600" role="alert">
              {error}
            </p>
          )}
          <Button type="submit" className="w-full" disabled={submitting || isLoading} aria-label="Update password">
            {submitting ? 'Updating…' : 'Update password'}
          </Button>
        </form>
        <button
          type="button"
          onClick={() => logout()}
          className="mt-4 block w-full text-center text-sm text-slate-600 hover:underline"
        >
          Sign out
        </button>
      </div>
    </div>
  )
}

export default ChangePasswordPage
