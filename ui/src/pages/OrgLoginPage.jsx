import { useState } from 'react'
import { Link, Navigate, useLocation, useNavigate } from 'react-router-dom'
import { Button } from '../components/ui/button'
import { buildTenantRoutes } from '../components/navigation/nav-routes'
import { useAuth } from '../context/AuthContext'
import { setActiveOrgIdCache } from '../lib/active-org-id'
import { STUDIO_TITLE } from '../studio/copy'

const postLoginPath = (profile, orgId) => {
  if (profile?.must_change_password) return '/change-password'
  const trimmed = String(orgId || '').trim()
  if (trimmed) return buildTenantRoutes(trimmed).home
  return '/app/home'
}

const OrgLoginPage = () => {
  const { loginOrg, isAuthenticated, isLoading, user } = useAuth()
  const navigate = useNavigate()
  const location = useLocation()
  const [username, setUsername] = useState('admin')
  const [orgId, setOrgId] = useState('default')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [submitting, setSubmitting] = useState(false)

  if (!isLoading && isAuthenticated) {
    const redirectTo = location.state?.from || postLoginPath(user, orgId)
    return <Navigate to={redirectTo} replace />
  }

  const handleSubmit = async (event) => {
    event.preventDefault()
    setError('')
    setSubmitting(true)
    try {
      const trimmedOrgId = orgId.trim()
      const profile = await loginOrg(username.trim(), trimmedOrgId, password)
      setActiveOrgIdCache(trimmedOrgId)
      const redirectTo = location.state?.from || postLoginPath(profile, trimmedOrgId)
      navigate(redirectTo, { replace: true })
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Login failed.')
    } finally {
      setSubmitting(false)
    }
  }

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">{STUDIO_TITLE}</h1>
        <p className="mt-1 text-sm text-slate-600">Organization workspace sign in</p>
        <form className="mt-6 space-y-4" onSubmit={handleSubmit}>
          <label className="block text-sm font-medium text-slate-700">
            <span className="block">Organization ID</span>
            <input
              type="text"
              required
              value={orgId}
              onChange={(e) => setOrgId(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
              aria-label="Organization ID"
            />
          </label>
          <label className="block text-sm font-medium text-slate-700">
            <span className="block">Username</span>
            <input
              type="text"
              autoComplete="username"
              required
              value={username}
              onChange={(e) => setUsername(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
              aria-label="Username"
            />
          </label>
          <label className="block text-sm font-medium text-slate-700">
            <span className="block">Password</span>
            <input
              type="password"
              autoComplete="current-password"
              required
              value={password}
              onChange={(e) => setPassword(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-3 py-2 text-sm focus:border-indigo-500 focus:outline-none focus:ring-2 focus:ring-indigo-200"
              aria-label="Password"
            />
          </label>
          {error && (
            <p className="text-sm text-red-600" role="alert">
              {error}
            </p>
          )}
          <Button type="submit" className="w-full" disabled={submitting || isLoading} aria-label="Sign in">
            {submitting ? 'Signing in…' : 'Sign in'}
          </Button>
        </form>
        <p className="mt-4 text-center text-sm text-slate-600">
          <Link to="/login" className="text-indigo-600 hover:underline">
            Back to sign-in options
          </Link>
        </p>
      </div>
    </div>
  )
}

export default OrgLoginPage
