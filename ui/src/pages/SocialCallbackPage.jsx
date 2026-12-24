import { useEffect, useState } from 'react'
import { Link } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { resolvePostLoginDestination } from '../lib/post-login-redirect'
import { exchangeSocialToken } from '../studio/auth-api'

const readExchangeToken = () => {
  const hash = window.location.hash.startsWith('#')
    ? window.location.hash.slice(1)
    : window.location.hash
  return (new URLSearchParams(hash).get('exchange') || '').trim()
}

const SocialCallbackPage = () => {
  const { loadProfile } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const [error, setError] = useState('')

  useEffect(() => {
    const token = readExchangeToken()
    if (window.location.hash) {
      window.history.replaceState(null, '', `${window.location.pathname}${window.location.search}`)
    }
    if (!token) {
      setError('This sign-in page opened without the one-time token. Start again from the sign-in page.')
      return
    }
    exchangeSocialToken(token)
      .then(() => loadProfile())
      .then((profile) => {
        const destination = resolvePostLoginDestination(profile)
        navigate(destination.path, { replace: true })
      })
      .catch(() => {
        setError('Social sign-in could not be completed. The one-time token may have expired. Start again from the sign-in page.')
      })
  }, [loadProfile, navigate])

  if (error) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
        <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
          <h1 className="text-lg font-semibold text-slate-900">Sign-in did not finish</h1>
          <p className="mt-2 text-sm text-slate-600" role="alert">
            {error}
          </p>
          <Link
            to="/login"
            className="mt-6 inline-block rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
          >
            Back to sign in
          </Link>
        </div>
      </div>
    )
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <p className="text-sm text-slate-600">Finishing sign-in…</p>
    </div>
  )
}

export default SocialCallbackPage
