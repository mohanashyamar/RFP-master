import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { resolveApiUrl } from '../lib/api-base-url'
import {
  buildLoginWithInviteHref,
  clearPendingInviteToken,
  getPendingInviteToken,
  savePendingInviteToken,
} from '../lib/pending-invite'
import { resolvePostLoginDestination } from '../lib/post-login-redirect'
import { AuthApiError, acceptInvitation, previewInvitation } from '../studio/auth-api'
import { STUDIO_TITLE } from '../studio/copy'

const readInviteToken = () => {
  const hash = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash
  const fromHash = (new URLSearchParams(hash).get('token') || '').trim()
  if (fromHash) return fromHash
  const search = new URLSearchParams(window.location.search)
  const fromQuery = (search.get('token') || search.get('invite') || '').trim()
  if (fromQuery) return fromQuery
  return getPendingInviteToken()
}

const InviteAcceptPage = () => {
  const { user, isAuthenticated, logout, loadProfile } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const [token] = useState(() => readInviteToken())
  const [preview, setPreview] = useState(null)
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [error, setError] = useState('')
  const [mismatchInfo, setMismatchInfo] = useState(null)
  const [done, setDone] = useState(null)
  const [submitting, setSubmitting] = useState(false)
  const [switchingAccount, setSwitchingAccount] = useState(false)

  useEffect(() => {
    if (window.location.hash || window.location.search.includes('token=') || window.location.search.includes('invite=')) {
      window.history.replaceState(null, '', window.location.pathname)
    }
    if (!token) {
      setError('Invitation is invalid or expired.')
      return
    }
    savePendingInviteToken(token)
    previewInvitation(token)
      .then((data) => {
        setPreview(data)
        setError('')
      })
      .catch((err) => {
        clearPendingInviteToken()
        setError(err instanceof Error ? err.message : 'Invitation is invalid or expired.')
      })
  }, [token])

  const signedInEmail = (user?.email || '').trim()
  const invitedEmail = (preview?.email || '').trim()
  const signedInAsInvitee = Boolean(
    isAuthenticated &&
      signedInEmail &&
      invitedEmail &&
      signedInEmail.toLowerCase() === invitedEmail.toLowerCase(),
  )
  const signedInAsDifferentUser = Boolean(
    isAuthenticated &&
      signedInEmail &&
      invitedEmail &&
      signedInEmail.toLowerCase() !== invitedEmail.toLowerCase(),
  )
  const activeMismatch = mismatchInfo || (
    signedInAsDifferentUser
      ? { signedInEmail, expectedEmail: invitedEmail }
      : null
  )

  const loginWithInviteHref = buildLoginWithInviteHref({
    token,
    orgId: preview?.org_id || '',
    email: preview?.email || '',
  })

  const handleSwitchAccount = async () => {
    setSwitchingAccount(true)
    setError('')
    try {
      savePendingInviteToken(token)
      await logout()
      setMismatchInfo(null)
      if (preview?.existing_user) {
        navigate(loginWithInviteHref, { replace: true })
      }
    } finally {
      setSwitchingAccount(false)
    }
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    if (!token || !preview) return
    setSubmitting(true)
    setError('')
    setMismatchInfo(null)
    try {
      const body = { token }
      if (preview.password_required) {
        body.password = password
      }
      if (displayName.trim()) body.display_name = displayName.trim()
      const result = await acceptInvitation(body)
      clearPendingInviteToken()
      if (result?.next === 'app' || result?.access_token || signedInAsInvitee) {
        try {
          const profile = await loadProfile()
          const destination = resolvePostLoginDestination(profile, result.org_id || '')
          if (profile?.must_change_password || profile?.mfa_enrollment_required) {
            navigate(destination.path, { replace: true })
            return
          }
        } catch {
          // Fall through to direct org navigation if profile refresh fails transiently.
        }
        if (result?.org_id) {
          navigate(`/app/orgs/${encodeURIComponent(result.org_id)}/home`, { replace: true })
          return
        }
      }
      setDone(result)
    } catch (err) {
      if (err instanceof AuthApiError && err.code === 'email_mismatch') {
        setMismatchInfo({
          signedInEmail: err.extra?.signed_in_email || signedInEmail,
          expectedEmail: err.extra?.expected_email || invitedEmail,
        })
        setError('')
      } else {
        setError(err instanceof Error ? err.message : 'Could not accept this invitation.')
      }
    } finally {
      setSubmitting(false)
    }
  }

  const orgLabel = preview?.org_display_name || preview?.org_id || done?.org_display_name || done?.org_id
  const ssoHref = done?.sso_authorize_path
    ? resolveApiUrl(done.sso_authorize_path)
    : preview?.org_id
      ? resolveApiUrl(`/api/auth/sso/${encodeURIComponent(preview.org_id)}/authorize`)
      : ''

  return (
    <div className="min-h-screen bg-gradient-to-b from-indigo-50 via-slate-50 to-white flex items-center justify-center px-4 py-10">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-lg shadow-indigo-100/60">
        <div className="flex items-center gap-3">
          <div className="w-10 h-10 rounded-xl flex items-center justify-center bg-indigo-600 text-white text-sm font-semibold">
            RS
          </div>
          <div>
            <h1 className="text-xl font-semibold text-slate-900">{STUDIO_TITLE}</h1>
            <p className="text-sm text-slate-600">Accept your invitation</p>
          </div>
        </div>

        {error && (
          <div className="mt-4 space-y-3">
            <p className="text-sm text-red-600" role="alert">
              {error}
            </p>
            {!preview && !done && (
              <div className="space-y-2 text-sm text-slate-600">
                <p>
                  Ask the person who invited you to send a new invitation. If you already have an
                  account, sign in with that account.
                </p>
                <Link to="/login" className="block text-center text-sm text-indigo-600 hover:underline">
                  Go to sign in
                </Link>
              </div>
            )}
          </div>
        )}

        {done && (
          <div className="mt-6 space-y-3">
            <p className="text-sm text-slate-700">
              You now have access to {done.org_display_name || done.org_id} as {done.role}.
              {done.next === 'sso' ? ' Continue with SSO to sign in.' : ' Sign in to continue.'}
            </p>
            {done.next === 'sso' && ssoHref ? (
              <a
                href={ssoHref}
                className="flex w-full items-center justify-center rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white hover:bg-indigo-700"
              >
                Continue with SSO
              </a>
            ) : (
              <Link to={loginWithInviteHref} className="block text-center text-sm text-indigo-600 hover:underline">
                Continue to sign in
              </Link>
            )}
          </div>
        )}

        {!done && preview && activeMismatch && (
          <div className="mt-6 space-y-4 rounded-xl border border-amber-200 bg-amber-50 p-4" role="alert">
            <p className="text-sm text-amber-950">
              You&apos;re signed in as{' '}
              <span className="font-semibold">{activeMismatch.signedInEmail}</span>, but this
              invitation for <span className="font-semibold">{orgLabel}</span> is addressed to{' '}
              <span className="font-semibold">{activeMismatch.expectedEmail}</span>.
            </p>
            <Button
              type="button"
              onClick={handleSwitchAccount}
              disabled={switchingAccount}
              className="w-full"
            >
              {switchingAccount ? 'Signing out…' : 'Sign out & switch account'}
            </Button>
          </div>
        )}

        {!done && preview && !activeMismatch && preview.existing_user && !signedInAsInvitee && (
          <div className="mt-6 space-y-4">
            <p className="text-sm text-slate-600">
              Invitation for <span className="font-medium text-slate-800">{preview.email}</span>{' '}
              to join {orgLabel} as {preview.role}.
            </p>
            <p className="text-sm text-slate-600">
              An account for <span className="font-medium text-slate-800">{preview.email}</span>{' '}
              already exists. Sign in as that account first so we can verify your identity and
              return you here automatically.
            </p>
            <Link
              to={loginWithInviteHref}
              onClick={() => savePendingInviteToken(token)}
              className="flex w-full items-center justify-center rounded-lg bg-indigo-600 px-4 py-2.5 text-sm font-medium text-white shadow-xs transition hover:bg-indigo-700"
            >
              Sign in first
            </Link>
          </div>
        )}

        {!done && preview && !activeMismatch && (!preview.existing_user || signedInAsInvitee) && (
          <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
            <p className="text-sm text-slate-600">
              Invitation for <span className="font-medium text-slate-800">{preview.email}</span>{' '}
              to join {orgLabel} as {preview.role}.
            </p>
            {!preview.existing_user && (
              <label className="block text-sm font-medium text-slate-700">
                <span className="block">Display name</span>
                <input
                  type="text"
                  value={displayName}
                  onChange={(e) => setDisplayName(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-600"
                  aria-label="Display name"
                />
              </label>
            )}
            {preview.password_required && (
              <label className="block text-sm font-medium text-slate-700">
                <span className="block">Choose a password</span>
                <input
                  type="password"
                  autoComplete="new-password"
                  required
                  minLength={8}
                  value={password}
                  onChange={(e) => setPassword(e.target.value)}
                  className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-600"
                  aria-label="New password"
                />
                <span className="mt-1 block text-xs font-normal text-slate-500">
                  Use a passphrase of at least 15 characters (8 characters minimum when MFA is required).
                </span>
              </label>
            )}
            {preview.force_sso && (
              <p className="text-sm text-slate-600">
                This organization requires SSO. Accept the invitation, then sign in with your identity provider.
              </p>
            )}
            {signedInAsInvitee && (
              <p className="text-sm text-emerald-700">
                Signed in as {preview.email}. Click below to join {orgLabel}.
              </p>
            )}
            <Button type="submit" className="w-full" disabled={submitting} aria-label="Accept invitation">
              {submitting ? 'Accepting…' : 'Accept invitation'}
            </Button>
          </form>
        )}
      </div>
    </div>
  )
}

export default InviteAcceptPage
