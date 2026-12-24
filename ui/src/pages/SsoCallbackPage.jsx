import { useEffect, useState } from 'react'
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
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4">
        <p className="text-sm text-red-600" role="alert">
          {error}
        </p>
      </div>
    )
  }

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4 text-sm text-slate-600">
      Completing SSO sign-in…
    </div>
  )
}

export default SsoCallbackPage
