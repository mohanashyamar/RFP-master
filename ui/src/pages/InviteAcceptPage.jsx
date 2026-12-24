import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { resolveApiUrl } from '../lib/api-base-url'
import { acceptInvitation, previewInvitation } from '../studio/auth-api'
import { STUDIO_TITLE } from '../studio/copy'

const readInviteToken = () => {
  const hash = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash
  return (new URLSearchParams(hash).get('token') || '').trim()
}

const InviteAcceptPage = () => {
  const [token] = useState(() => readInviteToken())
  const [preview, setPreview] = useState(null)
  const [password, setPassword] = useState('')
  const [displayName, setDisplayName] = useState('')
  const [error, setError] = useState('')
  const [done, setDone] = useState(null)
  const [submitting, setSubmitting] = useState(false)

  useEffect(() => {
    if (window.location.hash) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`)
    }
    if (!token) {
      setError('Invitation is invalid or expired.')
      return
    }
    previewInvitation(token)
      .then(setPreview)
      .catch((err) => {
        setError(err instanceof Error ? err.message : 'Invitation is invalid or expired.')
      })
  }, [token])

  const handleSubmit = async (event) => {
    event.preventDefault()
    if (!token || !preview) return
    setSubmitting(true)
    setError('')
    try {
      const body = { token }
      if (preview.password_required) body.password = password
      if (displayName.trim()) body.display_name = displayName.trim()
      const result = await acceptInvitation(body)
      setDone(result)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not accept this invitation.')
    } finally {
      setSubmitting(false)
    }
  }

  const orgLabel = preview?.org_display_name || preview?.org_id || done?.org_display_name || done?.org_id
  const loginHref = preview?.org_id
    ? `/login?org=${encodeURIComponent(preview.org_id)}`
    : '/login'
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
              You now have access to {done.org_display_name || done.org_id} as {done.role}. Sign in to continue.
            </p>
            {done.next === 'sso' && ssoHref ? (
              <a
                href={ssoHref}
                className="block text-center text-sm text-indigo-600 hover:underline"
              >
                Continue with SSO
              </a>
            ) : (
              <Link to={loginHref} className="block text-center text-sm text-indigo-600 hover:underline">
                Continue to sign in
              </Link>
            )}
          </div>
        )}

        {!done && preview && (
          <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
            <p className="text-sm text-slate-600">
              Invitation for <span className="font-medium text-slate-800">{preview.email}</span>
              {' '}to join {orgLabel} as {preview.role}.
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
                  Use at least 8 characters.
                </span>
              </label>
            )}
            {preview.force_sso && (
              <p className="text-sm text-slate-600">
                This organization requires SSO. Accept the invitation, then sign in with your identity provider.
              </p>
            )}
            {preview.existing_user && !preview.force_sso && (
              <p className="text-sm text-slate-600">
                You already have an account. Accept the invitation, then sign in with your existing credentials.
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
