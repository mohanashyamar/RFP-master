import PropTypes from 'prop-types'

const STATUS_STYLES = {
  running: 'bg-green-50 text-green-700',
  stopped: 'bg-slate-100 text-slate-600',
  loading: 'bg-slate-100 text-slate-500',
  error: 'bg-red-50 text-red-700',
}

const STATUS_LABELS = {
  running: 'Running',
  stopped: 'Stopped',
  loading: 'Loading…',
  error: 'Error',
}

const DOT_STYLES = {
  running: 'bg-green-500',
  stopped: 'bg-slate-400',
  loading: 'bg-slate-400 animate-pulse',
  error: 'bg-red-500',
}

export const ProjectStatusBadge = ({ status }) => {
  const safeStatus = STATUS_STYLES[status] ? status : 'stopped'
  return (
    <span
      className={`inline-flex items-center gap-1.5 text-xs font-medium px-2 py-0.5 rounded-full ${STATUS_STYLES[safeStatus]}`}
      aria-label={`Project status: ${STATUS_LABELS[safeStatus]}`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${DOT_STYLES[safeStatus]}`} aria-hidden="true" />
      {STATUS_LABELS[safeStatus]}
    </span>
  )
}

ProjectStatusBadge.propTypes = {
  status: PropTypes.oneOf(['running', 'stopped', 'loading', 'error']).isRequired,
}
