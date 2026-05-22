import PropTypes from 'prop-types'

export const IngestProgressBar = ({ progress }) => {
  if (!progress) return null
  const total = Number(progress.total) || 0
  const completed = Number(progress.completed) || 0
  const pct = total > 0 ? Math.min(100, Math.round((completed / total) * 100)) : null
  const phase = progress.phase ? String(progress.phase).replaceAll('_', ' ') : 'Working'

  return (
    <div className="space-y-1" role="status" aria-live="polite">
      <div className="flex justify-between text-xs text-indigo-800">
        <span className="capitalize">{phase}</span>
        {total > 0 ? (
          <span>
            {completed} / {total} files
            {pct === null ? '' : ` (${pct}%)`}
          </span>
        ) : (
          <span>Starting…</span>
        )}
      </div>
      <div className="h-2 w-full rounded-full bg-indigo-100 overflow-hidden">
        <div
          className="h-full bg-indigo-600 transition-all duration-300"
          style={{ width: pct === null ? '30%' : `${pct}%` }}
        />
      </div>
    </div>
  )
}

IngestProgressBar.propTypes = {
  progress: PropTypes.shape({
    total: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
    completed: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
    phase: PropTypes.string,
  }),
}
