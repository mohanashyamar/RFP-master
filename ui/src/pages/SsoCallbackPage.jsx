import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { resolvePostLoginDestination } from '../lib/post-login-redirect'
import { exchangeSsoToken } from '../studio/auth-api'

const readExchangeToken = () => {
  const hash = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash
  return (new URLSearchParams(hash).get('exchange') || '').trim()
}

const explainSsoError = (message) => {
  if (message === 'Missing SSO exchange token.') {
    return {
      title: 'SSO sign-in did not finish',
      detail:
        'This page opened without the one-time sign-in token. That usually means the identity provider returned you here directly, or the link was opened again after the token was already used.',
    }
  }
  return {
    title: 'SSO sign-in failed',
    detail:
      'The sign-in could not be completed. The one-time token may have expired or already been used. Return to sign in and start SSO again.',
  }
}

const SsoCallbackPage = () => {
  const { loadProfile } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const [error, setError] = useState('')

  useEffect(() => {
    const token = readExchangeToken()
    if (window.location.hash) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`)
    }
    if (!token) {
      setError('Missing SSO exchange token.')
      return
    }
    exchangeSsoToken(token)
      .then(() => loadProfile())
      .then((profile) => {
        const destination = resolvePostLoginDestination(profile)
        navigate(destination.path, { replace: true })
      })
      .catch((err) => {
        setError(err instanceof Error ? err.message : 'SSO sign-in failed.')
      })
  }, [loadProfile, navigate])

  if (error) {
    const explanation = explainSsoError(error)
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
        <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
          <h1 className="text-lg font-semibold text-slate-900">{explanation.title}</h1>
          <p className="mt-2 text-sm text-slate-600" role="alert">
            {explanation.detail}
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Link
              to="/login"
              className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
            >
              Back to sign in
            </Link>
            <Link
              to="/login"
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              Try again
            </Link>
          </div>
        </div>
      </div>
    )
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 text-sm text-slate-600">
      Completing SSO sign-in…
    </div>
  )
}

export default SsoCallbackPage
