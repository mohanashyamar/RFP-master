import PropTypes from 'prop-types'

const SPINNER_CLASS = 'w-3.5 h-3.5 animate-spin'
const ICON_CLASS = 'w-3.5 h-3.5'

export function DashboardRefreshButton({ loading, onRefresh }) {
  const iconClassName = loading ? SPINNER_CLASS : ICON_CLASS
  return (
    <button
      type="button"
      onClick={onRefresh}
      disabled={loading}
      className="text-xs text-indigo-500 hover:text-indigo-700 disabled:opacity-40 flex items-center gap-1"
    >
      <svg
        className={iconClassName}
        fill="none"
        viewBox="0 0 24 24"
        stroke="currentColor"
        strokeWidth={2}
        aria-hidden="true"
      >
        <path
          strokeLinecap="round"
          strokeLinejoin="round"
          d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15"
        />
      </svg>
      Refresh
    </button>
  )
}

DashboardRefreshButton.propTypes = {
  loading: PropTypes.bool.isRequired,
  onRefresh: PropTypes.func.isRequired,
}
