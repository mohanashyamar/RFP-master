import { useEffect, useState } from 'react'
import { Navigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { fetchTrialStatus } from '../studio/auth-api'
import { STUDIO_TITLE } from '../studio/copy'

const LoginWelcomePage = () => {
  const { isAuthenticated, isLoading, user, startTrial, logout } = useAuth()
  const [trialEnabled, setTrialEnabled] = useState(false)
  const [error, setError] = useState('')
  const [starting, setStarting] = useState(false)

  useEffect(() => {
    fetchTrialStatus()
      .then((status) => setTrialEnabled(Boolean(status?.enabled)))
      .catch(() => setTrialEnabled(false))
  }, [])

  if (!isLoading && !isAuthenticated) {
    return <Navigate to="/login" replace />
  }
  if (!isLoading && (user?.org_grants || []).length > 0) {
    return <Navigate to="/" replace />
  }

  const handleTrial = async () => {
    setError('')
    setStarting(true)
    try {
      await startTrial()
      window.location.assign('/')
    } catch (err) {
      const message = err instanceof Error ? err.message : 'The demo could not start.'
      if (message.includes('Rate limit') || message.includes('Too many trial')) {
        setError('Too many demo sessions were started from this network. Wait a minute, then try again.')
      } else {
        setError(message)
      }
      setStarting(false)
    }
  }

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4 py-10">
      <div className="w-full max-w-lg rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">Welcome to {STUDIO_TITLE}</h1>
        <p className="mt-3 text-sm text-slate-700">
          You are signed in
          {user?.email ? ` as ${user.email}` : ''}. This account is not in an organization yet,
          so there is no workspace to open.
        </p>
        <p className="mt-3 text-sm text-slate-600">
          Ask an administrator to invite this email address. After you accept the invitation,
          sign in again to open that workspace.
        </p>
        {trialEnabled ? (
          <button
            type="button"
            onClick={handleTrial}
            disabled={starting}
            className="mt-6 w-full rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
          >
            {starting ? 'Starting the demo…' : 'Try the demo workspace'}
          </button>
        ) : null}
        {error ? (
          <p className="mt-3 text-sm text-red-700" role="alert">
            {error}
          </p>
        ) : null}
        <button
          type="button"
          onClick={() => logout()}
          className="mt-6 block w-full text-center text-sm text-slate-600 hover:underline"
        >
          Sign out
        </button>
      </div>
    </div>
  )
}

export default LoginWelcomePage
