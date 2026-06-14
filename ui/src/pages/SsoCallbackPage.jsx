import { useEffect, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import { resolvePostLoginDestination } from '../lib/post-login-redirect'
import { exchangeSsoToken } from '../studio/auth-api'

const SsoCallbackPage = () => {
  const [searchParams] = useSearchParams()
  const { loadProfile } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const [error, setError] = useState('')

  useEffect(() => {
    const token = (searchParams.get('exchange') || '').trim()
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
  }, [searchParams, loadProfile, navigate])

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
