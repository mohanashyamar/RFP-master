import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../../context/AuthContext'
import { consumeSessionEndReason } from '../../lib/trial-session'

export const RequireAuth = () => {
  const { isAuthenticated, isLoading, mustChangePassword, mfaEnrollmentRequired, sessionHold, retrySession } = useAuth()
  const location = useLocation()

  if (isLoading) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center text-sm text-slate-600">
        Checking session…
      </div>
    )
  }

  if (sessionHold) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4">
        <div className="max-w-md rounded-xl border border-amber-200 bg-amber-50 p-4 text-sm text-amber-900">
          <p className="font-semibold">Sign-in is temporarily busy</p>
          <p className="mt-1">Your session is still saved. Wait a moment, then try again.</p>
          <button
            type="button"
            onClick={() => retrySession()}
            className="mt-3 text-sm font-medium text-indigo-700 hover:underline"
          >
            Try again
          </button>
        </div>
      </div>
    )
  }

  if (!isAuthenticated) {
    const reason = consumeSessionEndReason()
    const loginPath = reason === 'trial_expired' ? '/login?reason=trial_expired' : '/login'
    return <Navigate to={loginPath} replace state={{ from: location.pathname }} />
  }

  if (mustChangePassword && location.pathname !== '/change-password') {
    return <Navigate to="/change-password" replace />
  }

  if (mfaEnrollmentRequired && location.pathname !== '/enroll-mfa') {
    return <Navigate to="/enroll-mfa" replace />
  }

  return <Outlet />
}
