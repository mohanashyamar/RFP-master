import { Link } from 'react-router-dom'
import { STUDIO_TITLE } from '../studio/copy'

const LoginPortalPage = () => (
  <div className="min-h-screen bg-slate-50 flex items-center justify-center px-4">
    <div className="w-full max-w-md rounded-xl border border-slate-200 bg-white p-8 shadow-sm">
      <h1 className="text-xl font-semibold text-slate-900">{STUDIO_TITLE}</h1>
        <p className="mt-1 text-sm text-slate-600">Dev bootstrap sign-in (not for production)</p>
      <div className="mt-6 space-y-3">
        <Link
          to="/login/vendor"
          className="block w-full rounded-md border border-slate-300 px-4 py-3 text-center text-sm font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-indigo-600"
          aria-label="Vendor platform sign in"
        >
          Vendor platform
        </Link>
        <Link
          to="/login/org"
          className="block w-full rounded-md border border-slate-300 px-4 py-3 text-center text-sm font-medium text-slate-800 hover:bg-slate-50 focus:outline-none focus:ring-2 focus:ring-indigo-600"
          aria-label="Organization sign in"
        >
          Organization workspace
        </Link>
      </div>
      <p className="mt-6 text-center text-sm text-slate-600">
        <Link to="/login" className="text-indigo-600 hover:underline">
          Back to workspace sign in
        </Link>
      </p>
    </div>
  </div>
)

export default LoginPortalPage
