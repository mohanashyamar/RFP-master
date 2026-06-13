import { Link } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { STUDIO_TITLE } from '../studio/copy'

const LoginNoAccessPage = () => {
  const { logout } = useAuth()

  const handleSignOut = async () => {
    await logout()
  }

  return (
    <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4">
      <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-xl font-semibold text-slate-900">{STUDIO_TITLE}</h1>
        <p className="mt-3 text-sm text-slate-700" role="alert">
          Your account is signed in but has no organization workspace access. Ask your administrator
          to invite you to an organization.
        </p>
        <div className="mt-6 flex flex-col gap-2">
          <Link
            to="/login"
            className="text-center text-sm text-indigo-600 hover:underline"
            aria-label="Back to sign in"
          >
            Back to sign in
          </Link>
          <button
            type="button"
            onClick={handleSignOut}
            className="text-center text-sm text-slate-600 hover:underline"
            aria-label="Sign out"
          >
            Sign out
          </button>
        </div>
      </div>
    </div>
  )
}

export default LoginNoAccessPage
