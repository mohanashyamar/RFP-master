import PropTypes from 'prop-types'

export const IngestProgressBar = ({ progress }) => {
  if (!progress) return null
  const total = Number(progress.total) || 0
  const completed = Number(progress.completed) || 0
  const pct = total > 0 ? Math.min(100, Math.round((completed / total) * 100)) : null
  const phase = progress.phase ? String(progress.phase).replaceAll('_', ' ') : 'Working'
  const fileName = progress.file_name ? String(progress.file_name) : ''
  const stage = progress.stage ? String(progress.stage) : ''
  const unitLabel = progress.phase === 'ingest_file' ? 'files' : 'steps'

  return (
    <div className="space-y-1" role="status" aria-live="polite">
      <div className="flex justify-between text-xs text-indigo-800 gap-2">
        <span className="capitalize truncate">
          {phase}
          {fileName ? `: ${fileName}` : ''}
          {stage ? ` (${stage})` : ''}
        </span>
        {total > 0 ? (
          <span className="shrink-0">
            {completed} / {total} {unitLabel}
            {pct === null ? '' : ` (${pct}%)`}
          </span>
        ) : (
          <span className="shrink-0">Starting…</span>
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
    file_name: PropTypes.string,
    file_path: PropTypes.string,
    stage: PropTypes.string,
  }),
}
