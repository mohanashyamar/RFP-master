import { useEffect, useState } from 'react'
import { Navigate } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { useSafeNavigate } from '../hooks/useSafeNavigate'
import {
  createFirstWorkspace,
  fetchAuthPublicConfig,
  fetchTrialStatus,
} from '../studio/auth-api'
import { STUDIO_TITLE } from '../studio/copy'

const LoginWelcomePage = () => {
  const { isAuthenticated, isLoading, user, startTrial, loadProfile, logout } = useAuth()
  const navigate = useSafeNavigate('/app/home')
  const [trialEnabled, setTrialEnabled] = useState(false)
  const [selfSignupEnabled, setSelfSignupEnabled] = useState(true)
  const [workspaceType, setWorkspaceType] = useState('personal')
  const [workspaceName, setWorkspaceName] = useState('')
  const [creating, setCreating] = useState(false)
  const [starting, setStarting] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    fetchTrialStatus()
      .then((status) => setTrialEnabled(Boolean(status?.enabled)))
      .catch(() => setTrialEnabled(false))
    fetchAuthPublicConfig()
      .then((cfg) => {
        if (cfg && typeof cfg.self_signup_enabled === 'boolean') {
          setSelfSignupEnabled(cfg.self_signup_enabled)
        }
      })
      .catch(() => {})
  }, [])

  if (!isLoading && !isAuthenticated) {
    return <Navigate to="/login" replace />
  }
  if (!isLoading && (user?.org_grants || []).length > 0) {
    return <Navigate to="/" replace />
  }

  const handleCreateWorkspace = async (event) => {
    event.preventDefault()
    setError('')
    if (workspaceType === 'team' && !workspaceName.trim()) {
      setError('Enter your company or team workspace name.')
      return
    }
    setCreating(true)
    try {
      const result = await createFirstWorkspace({
        workspaceType,
        workspaceName: workspaceType === 'personal' ? workspaceName.trim() : '',
        companyName: workspaceType === 'team' ? workspaceName.trim() : '',
      })
      await loadProfile()
      if (result?.org_id) {
        navigate(`/app/orgs/${encodeURIComponent(result.org_id)}/home`, { replace: true })
        return
      }
      navigate('/app/home', { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Could not create your workspace.')
      setCreating(false)
    }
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

        {selfSignupEnabled ? (
          <form onSubmit={handleCreateWorkspace} className="mt-5 space-y-4 rounded-xl border border-slate-200 bg-slate-50/70 p-4">
            <h2 className="text-sm font-semibold text-slate-900">Create your own workspace</h2>
            <div className="grid grid-cols-2 gap-2">
              <button
                type="button"
                onClick={() => setWorkspaceType('personal')}
                aria-pressed={workspaceType === 'personal'}
                className={`rounded-lg border px-3 py-2 text-xs font-medium transition ${
                  workspaceType === 'personal'
                    ? 'border-indigo-600 bg-indigo-50 text-indigo-900'
                    : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                }`}
              >
                Personal workspace
              </button>
              <button
                type="button"
                onClick={() => setWorkspaceType('team')}
                aria-pressed={workspaceType === 'team'}
                className={`rounded-lg border px-3 py-2 text-xs font-medium transition ${
                  workspaceType === 'team'
                    ? 'border-indigo-600 bg-indigo-50 text-indigo-900'
                    : 'border-slate-300 bg-white text-slate-700 hover:bg-slate-50'
                }`}
              >
                Company / Team
              </button>
            </div>
            <label className="block">
              <span className="text-xs font-medium text-slate-700">
                {workspaceType === 'team' ? 'Company or team name' : 'Workspace name (optional)'}
              </span>
              <input
                type="text"
                value={workspaceName}
                onChange={(e) => setWorkspaceName(e.target.value)}
                required={workspaceType === 'team'}
                maxLength={80}
                placeholder={workspaceType === 'team' ? 'Acme Corp' : 'My Workspace'}
                className="mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-100"
              />
            </label>
            <button
              type="submit"
              disabled={creating}
              className="w-full rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-60"
            >
              {creating ? 'Creating workspace…' : 'Create my workspace'}
            </button>
          </form>
        ) : (
          <p className="mt-3 text-sm text-slate-600">
            Ask an administrator to invite this email address. After you accept the invitation,
            sign in again to open that workspace.
          </p>
        )}

        {trialEnabled ? (
          <button
            type="button"
            onClick={handleTrial}
            disabled={starting}
            className="mt-4 w-full rounded-lg border border-slate-300 bg-white px-4 py-2 text-sm font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-60"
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
