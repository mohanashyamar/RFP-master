import PropTypes from 'prop-types'
import { Link } from 'react-router-dom'

const TAB_BASE =
  'flex min-h-10 flex-1 items-center justify-center rounded-md px-3 py-2 text-center text-sm font-medium transition focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-indigo-500 focus-visible:ring-offset-1'
const TAB_ACTIVE = 'bg-white text-indigo-700 shadow-sm'
const TAB_IDLE = 'text-slate-600 hover:bg-white/70 hover:text-slate-900'

const Tab = ({ active, to, children }) =>
  active ? (
    <span aria-current="page" className={`${TAB_BASE} ${TAB_ACTIVE}`}>
      {children}
    </span>
  ) : (
    <Link to={to} className={`${TAB_BASE} ${TAB_IDLE}`}>
      {children}
    </Link>
  )

Tab.propTypes = {
  active: PropTypes.bool.isRequired,
  to: PropTypes.string.isRequired,
  children: PropTypes.node.isRequired,
}

/**
 * Segmented "Sign in | Create account" switcher shown at the top of the auth card.
 * The active mode is rendered as a non-link with aria-current="page".
 */
export const AuthModeTabs = ({ mode, signInHref = '/login', signUpHref = '/signup' }) => (
  <nav
    aria-label="Sign in or create account"
    className="mb-5 grid grid-cols-2 gap-1 rounded-lg bg-slate-100 p-1"
  >
    <Tab active={mode === 'signin'} to={signInHref}>
      Sign in
    </Tab>
    <Tab active={mode === 'signup'} to={signUpHref}>
      Create account
    </Tab>
  </nav>
)

AuthModeTabs.propTypes = {
  mode: PropTypes.oneOf(['signin', 'signup']).isRequired,
  signInHref: PropTypes.string,
  signUpHref: PropTypes.string,
}

export default AuthModeTabs
