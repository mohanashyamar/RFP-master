import { Navigate, Outlet } from 'react-router-dom'
import { useAuth } from '../../context/AuthContext'

export const RequireVendor = () => {
  const { isPlatformAdmin, isLoading } = useAuth()

  if (isLoading) {
    return (
      <div className="min-h-screen bg-slate-50 flex items-center justify-center text-sm text-slate-600">
        Checking session…
      </div>
    )
  }

  if (!isPlatformAdmin) {
    return <Navigate to="/app/home" replace />
  }

  return <Outlet />
}
