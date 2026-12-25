import { Link } from 'react-router-dom'
import { useAuth } from '../context/AuthContext'
import { STUDIO_TITLE } from '../studio/copy'

const NotFoundPage = () => {
  const { isAuthenticated } = useAuth()
  const homeTo = isAuthenticated ? '/' : '/login'
  const homeLabel = isAuthenticated ? 'Back to home' : 'Back to sign in'

  return (
    <div className="flex min-h-screen items-center justify-center bg-slate-50 px-4">
      <div className="w-full max-w-md rounded-2xl border border-slate-200 bg-white p-8 shadow-sm">
        <h1 className="text-lg font-semibold text-slate-900">Page not found</h1>
        <p className="mt-2 text-sm text-slate-600">
          This address is not a {STUDIO_TITLE} page. Check the link, or return to sign in.
        </p>
        <Link
          to={homeTo}
          className="mt-6 inline-flex rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700"
        >
          {homeLabel}
        </Link>
      </div>
    </div>
  )
}

export default NotFoundPage
