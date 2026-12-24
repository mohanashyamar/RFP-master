import { Navigate, Outlet, useLocation } from 'react-router-dom'
import { useAuth } from '../../context/AuthContext'
import { consumeSessionEndReason } from '../../lib/trial-session'

export const RequireAuth = () => {
  const { isAuthenticated, isLoading, mustChangePassword, mfaEnrollmentRequired } = useAuth()
  const location = useLocation()

  if (isLoading) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center text-sm text-slate-600">
        Checking session…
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
