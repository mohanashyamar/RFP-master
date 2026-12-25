import { Link } from 'react-router-dom'
import { Button } from '../ui/button'
import { useAuth } from '../../context/AuthContext'

export const AuthUserMenu = () => {
  const { user, logout, isAuthenticated } = useAuth()

  if (!isAuthenticated || !user) {
    return null
  }

  const handleLogout = () => {
    logout().catch(() => {})
  }

  const handleLogoutKeyDown = (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      handleLogout()
    }
  }

  return (
    <div className="flex items-center gap-2 pl-2 border-l border-slate-200">
      <span className="hidden max-w-[10rem] truncate text-xs text-slate-600 sm:inline" title={user.email}>
        {user.display_name || user.email}
      </span>
      {!user.is_trial ? (
        <Link
          to="/account/security"
          className="rounded-md px-2 py-1 text-xs font-medium text-slate-700 hover:bg-slate-100 hover:text-slate-900"
        >
          Security
        </Link>
      ) : null}
      <Button
        type="button"
        variant="outline"
        size="sm"
        onClick={handleLogout}
        onKeyDown={handleLogoutKeyDown}
        aria-label="Sign out"
        tabIndex={0}
      >
        Sign out
      </Button>
    </div>
  )
}
