import { COPY } from '../../studio/copy'
import { STATUS_LABELS } from '../../studio/messages'
import PropTypes from 'prop-types'

const stepDotTextClass = (active, done) => {
  if (active) return 'text-indigo-700 font-medium'
  if (done) return 'text-slate-600'
  return 'text-slate-400'
}

const stepDotMarkerClass = (active, done) => {
  if (done) return 'bg-emerald-500'
  if (active) return 'bg-indigo-600'
  return 'bg-slate-300'
}

const StepDot = ({ label, active, done }) => (
  <div className={`flex items-center gap-2 text-sm ${stepDotTextClass(active, done)}`}>
    <span className={`w-2 h-2 rounded-full ${stepDotMarkerClass(active, done)}`} aria-hidden />
    {label}
  </div>
)

const formatLastIndexed = (iso) => {
  if (!iso) return ''
  const date = new Date(iso)
  if (Number.isNaN(date.getTime())) return iso
  return date.toLocaleString()
}

export const StatusStrip = ({
  hasFiles,
  indexed,
  status,
  lastIndexedAt,
  structureLabel,
  hasCollections,
}) => {
  const searchReady = status === 'ready'
  const lastLabel = formatLastIndexed(lastIndexedAt)
  return (
    <div
      className="flex flex-wrap items-center gap-4 py-3 px-4 bg-slate-100 rounded-lg mb-6"
      role="status"
      aria-live="polite"
    >
      <StepDot label="Structure" active={!hasCollections} done={hasCollections} />
      <span className="text-slate-300" aria-hidden>→</span>
      <StepDot label="Files" active={!hasFiles} done={hasFiles} />
      <span className="text-slate-300" aria-hidden>→</span>
      <StepDot label="Indexed" active={hasFiles && !indexed} done={indexed} />
      {lastLabel && (
        <span className="text-xs text-slate-500">
          {COPY.lastIndexedLabel}: {lastLabel}
        </span>
      )}
      <span className="text-slate-300" aria-hidden>→</span>
      <StepDot
        label={searchReady ? 'Search ready' : STATUS_LABELS[status] || 'Search'}
        active={indexed && !searchReady}
        done={searchReady}
      />
      {structureLabel && (
        <span className="text-xs text-indigo-700 ml-auto truncate max-w-md">
          {structureLabel}
        </span>
      )}
    </div>
  )
}

StatusStrip.propTypes = {
  hasCollections: PropTypes.bool,
  hasFiles: PropTypes.bool,
  indexed: PropTypes.bool,
  lastIndexedAt: PropTypes.string,
  status: PropTypes.string,
  structureLabel: PropTypes.string,
}
StepDot.propTypes = {
  active: PropTypes.bool,
  done: PropTypes.bool,
  label: PropTypes.string.isRequired,
}
