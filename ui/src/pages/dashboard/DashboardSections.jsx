import PropTypes from 'prop-types'
import { formatChunkCount } from './dashboard-status'

function StatusPill({ ok }) {
  return (
    <span
      className={`inline-flex items-center gap-1 text-xs font-medium px-2 py-0.5 rounded-full ${
        ok ? 'bg-green-50 text-green-700' : 'bg-red-50 text-red-600'
      }`}
    >
      <span className={`w-1.5 h-1.5 rounded-full ${ok ? 'bg-green-500' : 'bg-red-500'}`} />
      {ok ? 'Ready' : 'Not ready'}
    </span>
  )
}

StatusPill.propTypes = {
  ok: PropTypes.bool.isRequired,
}

function StatCard({ label, value, sub, ok }) {
  return (
    <div className="bg-white border border-slate-200 rounded-xl p-5">
      <div className="flex items-start justify-between">
        <p className="text-xs text-slate-500 font-medium uppercase tracking-wide">{label}</p>
        {ok !== undefined && <StatusPill ok={ok} />}
      </div>
      <p className="text-2xl font-bold text-slate-900 mt-2">{value ?? '—'}</p>
      {sub && <p className="text-xs text-slate-400 mt-0.5">{sub}</p>}
    </div>
  )
}

StatCard.propTypes = {
  label: PropTypes.string.isRequired,
  value: PropTypes.oneOfType([PropTypes.string, PropTypes.number]),
  sub: PropTypes.string,
  ok: PropTypes.bool,
}

export const DashboardStatGrid = ({
  playgroundMode,
  health,
  status,
  apiOk,
  dbOk,
  llmSet,
}) => (
  <div className="grid grid-cols-2 gap-4">
    <StatCard label="API Server" value={health?.status ?? 'offline'} ok={apiOk} />
    <StatCard
      label={playgroundMode ? 'Playground index' : 'Search index'}
      value={health?.db_ready ? 'ready' : 'not loaded'}
      ok={dbOk}
    />
    <StatCard
      label={playgroundMode ? 'Playground chunks' : 'Indexed content'}
      value={formatChunkCount(status?.chunk_count)}
      sub={playgroundMode ? 'bench playground' : 'chunks across deployment'}
      ok={dbOk && (status?.chunk_count ?? 0) > 0}
    />
    <StatCard
      label="Answer generation"
      value={llmSet ? 'Configured' : 'Not configured'}
      sub={llmSet ? 'LLM ready for organizations' : 'Set provider in Platform settings'}
      ok={llmSet}
    />
  </div>
)

DashboardStatGrid.propTypes = {
  playgroundMode: PropTypes.bool.isRequired,
  health: PropTypes.object,
  status: PropTypes.object,
  apiOk: PropTypes.bool.isRequired,
  dbOk: PropTypes.bool.isRequired,
  llmSet: PropTypes.bool.isRequired,
}

export const DashboardIndexedDocuments = ({ sourceFiles }) => {
  if (!sourceFiles?.length) return null
  return (
    <div className="bg-white border border-slate-200 rounded-xl p-5">
      <p className="text-xs font-medium text-slate-500 uppercase tracking-wide mb-3">
        Indexed Documents ({sourceFiles.length})
      </p>
      <ul className="space-y-1.5 max-h-64 overflow-y-auto">
        {sourceFiles.map((src) => (
          <li key={src} className="flex items-center gap-2 text-sm text-slate-700">
            <svg
              className="w-3.5 h-3.5 text-slate-400 flex-shrink-0"
              fill="none"
              viewBox="0 0 24 24"
              stroke="currentColor"
              strokeWidth={2}
            >
              <path
                strokeLinecap="round"
                strokeLinejoin="round"
                d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z"
              />
            </svg>
            {src}
          </li>
        ))}
      </ul>
    </div>
  )
}

DashboardIndexedDocuments.propTypes = {
  sourceFiles: PropTypes.arrayOf(PropTypes.string),
}

export const DashboardPlaygroundAlerts = ({ loading, apiOk, dbOk, playgroundMode, chunkCount }) => {
  if (loading || !playgroundMode) return null
  if (!apiOk) {
    return (
      <div className="bg-amber-50 border border-amber-200 rounded-xl p-5 text-sm text-amber-800">
        <p className="font-semibold mb-1">API server is not running</p>
        <p className="text-xs">
          Run <code className="font-mono bg-amber-100 px-1 rounded">python app.py start</code> from
          the project root, then refresh.
        </p>
      </div>
    )
  }
  if (!dbOk) {
    return (
      <div className="bg-amber-50 border border-amber-200 rounded-xl p-5 text-sm text-amber-800">
        <p className="font-semibold mb-1">Playground vector store not loaded</p>
        <p className="text-xs">
          Check API logs or restart the server. After models load, use{' '}
          <strong>Playground corpus</strong> to upload and Ingest.
        </p>
      </div>
    )
  }
  if ((chunkCount ?? 0) === 0) {
    return (
      <div className="bg-amber-50 border border-amber-200 rounded-xl p-5 text-sm text-amber-800">
        <p className="font-semibold mb-1">Playground index is empty</p>
        <p className="text-xs">
          Upload sample files on <strong>Playground corpus</strong>, then click <strong>Ingest</strong>.
        </p>
      </div>
    )
  }
  return null
}

DashboardPlaygroundAlerts.propTypes = {
  loading: PropTypes.bool.isRequired,
  apiOk: PropTypes.bool.isRequired,
  dbOk: PropTypes.bool.isRequired,
  playgroundMode: PropTypes.bool.isRequired,
  chunkCount: PropTypes.number,
}
