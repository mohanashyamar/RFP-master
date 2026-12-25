import PropTypes from 'prop-types'
import { STUDIO_TITLE } from '../../studio/copy'

export const AuthCardLayout = ({ subtitle, children, footer = null }) => (
  <div className="min-h-screen bg-gradient-to-b from-slate-50 via-white to-slate-100/70 flex flex-col items-center justify-center px-4 py-10">
    <div className="w-full max-w-md">
      <div className="mb-6 flex flex-col items-center text-center">
        <div className="w-11 h-11 rounded-xl flex items-center justify-center bg-indigo-600 text-white text-sm font-semibold shadow-sm shadow-indigo-200">
          RS
        </div>
        <h1 className="mt-3 text-xl font-semibold tracking-tight text-slate-900">
          {STUDIO_TITLE}
        </h1>
        {subtitle && (
          <p className="mt-1 text-sm text-slate-600">{subtitle}</p>
        )}
      </div>

      <div className="rounded-2xl border border-slate-200/90 bg-white p-7 shadow-sm shadow-slate-200/60">
        {children}
      </div>

      {footer && <div className="mt-6">{footer}</div>}
    </div>
  </div>
)

AuthCardLayout.propTypes = {
  subtitle: PropTypes.string,
  children: PropTypes.node.isRequired,
  footer: PropTypes.node,
}

export default AuthCardLayout
