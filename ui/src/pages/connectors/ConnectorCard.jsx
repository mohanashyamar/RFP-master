import { useState } from 'react'
import PropTypes from 'prop-types'
import { getConnectorSchema } from './connector-schemas'

const statusBadge = (status) => {
  const s = String(status || 'never').toLowerCase()
  if (s === 'completed') return 'bg-emerald-50 text-emerald-700 border-emerald-200'
  if (s === 'partial') return 'bg-amber-50 text-amber-700 border-amber-200'
  if (s === 'failed') return 'bg-rose-50 text-rose-700 border-rose-200'
  return 'bg-slate-50 text-slate-600 border-slate-200'
}

export function ConnectorCard({
  connector,
  busyId,
  syncRuns,
  onTest,
  onSync,
  onToggleHistory,
  onEdit,
  onDelete,
}) {
  const [historyOpen, setHistoryOpen] = useState(false)
  const schema = getConnectorSchema(connector.connector_type)
  const isBusy = busyId === connector.connector_id
  const runs = syncRuns || []

  const handleToggleHistory = () => {
    const next = !historyOpen
    setHistoryOpen(next)
    if (next) {
      onToggleHistory(connector.connector_id)
    }
  }

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-5 shadow-sm space-y-4">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="space-y-1">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="text-base font-semibold text-slate-900">{connector.name}</h3>
            <span className={`inline-flex items-center rounded-full border px-2.5 py-0.5 text-xs font-medium ${schema.badgeClass}`}>
              {schema.label}
            </span>
            <span className={`inline-flex items-center rounded-full border px-2 py-0.5 text-xs font-medium ${statusBadge(connector.last_sync_status)}`}>
              {connector.last_sync_status || 'never'}
            </span>
          </div>
          <p className="text-xs text-slate-500">
            {connector.last_sync_at
              ? `Last synced: ${connector.last_sync_at}`
              : 'Not synced yet'}
            {connector.has_credentials ? ' · Credentials encrypted' : ''}
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            disabled={isBusy}
            onClick={() => onTest(connector)}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            Test
          </button>
          <button
            type="button"
            disabled={isBusy}
            onClick={() => onSync(connector, false)}
            className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            {isBusy ? 'Working…' : 'Sync now'}
          </button>
          <button
            type="button"
            disabled={isBusy}
            onClick={() => onSync(connector, true)}
            className="rounded-lg border border-indigo-200 bg-indigo-50 px-3 py-1.5 text-xs font-medium text-indigo-700 hover:bg-indigo-100 disabled:opacity-50"
          >
            Full sync
          </button>
          <button
            type="button"
            disabled={isBusy}
            onClick={() => onEdit(connector)}
            className="rounded-lg border border-slate-200 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50 disabled:opacity-50"
          >
            Edit
          </button>
          <button
            type="button"
            disabled={isBusy}
            onClick={() => onDelete(connector)}
            className="rounded-lg border border-rose-200 px-3 py-1.5 text-xs font-medium text-rose-700 hover:bg-rose-50 disabled:opacity-50"
          >
            Delete
          </button>
        </div>
      </div>

      <div className="flex items-center justify-between border-t border-slate-100 pt-3 text-xs text-slate-500">
        <span>
          Interval: {connector.sync_interval_minutes > 0 ? `Every ${connector.sync_interval_minutes} min` : 'Manual'}
        </span>
        <button
          type="button"
          onClick={handleToggleHistory}
          className="font-medium text-indigo-600 hover:text-indigo-800"
        >
          {historyOpen ? 'Hide sync history' : 'View sync history'}
        </button>
      </div>

      {historyOpen ? (
        <div className="rounded-lg border border-slate-100 bg-slate-50 p-3 space-y-2">
          {runs.length === 0 ? (
            <p className="text-xs text-slate-500">No sync runs recorded yet.</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="min-w-full text-left text-xs">
                <thead className="text-slate-500 border-b border-slate-200">
                  <tr>
                    <th className="py-1 pr-3">Status</th>
                    <th className="py-1 pr-3">Mode</th>
                    <th className="py-1 pr-3">Added</th>
                    <th className="py-1 pr-3">Updated</th>
                    <th className="py-1 pr-3">Skipped</th>
                    <th className="py-1 pr-3">Deleted</th>
                    <th className="py-1 pr-3">Duration</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-slate-200">
                  {runs.map((run) => (
                    <tr key={run.run_id}>
                      <td className="py-1.5 pr-3 font-medium">{run.status}</td>
                      <td className="py-1.5 pr-3">{run.full_sync ? 'Full' : 'Incremental'}</td>
                      <td className="py-1.5 pr-3">{run.items_added}</td>
                      <td className="py-1.5 pr-3">{run.items_updated}</td>
                      <td className="py-1.5 pr-3">{run.items_skipped}</td>
                      <td className="py-1.5 pr-3">{run.items_deleted}</td>
                      <td className="py-1.5 pr-3">{run.duration_ms} ms</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </div>
      ) : null}
    </div>
  )
}

ConnectorCard.propTypes = {
  connector: PropTypes.object.isRequired,
  busyId: PropTypes.string,
  syncRuns: PropTypes.array,
  onTest: PropTypes.func.isRequired,
  onSync: PropTypes.func.isRequired,
  onToggleHistory: PropTypes.func.isRequired,
  onEdit: PropTypes.func.isRequired,
  onDelete: PropTypes.func.isRequired,
}
