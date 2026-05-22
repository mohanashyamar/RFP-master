import { useCallback, useEffect, useState } from 'react'
import { Button } from '../../components/ui/button'
import LogStatus from '../../components/LogStatus'
import { getRetrievalAudit } from '../../studio/logs-api'

const formatTimestamp = (ts) => {
  if (!ts) return '—'
  try {
    return new Date(ts).toLocaleString()
  } catch {
    return ts
  }
}

const formatScore = (score) => {
  if (score == null || Number.isNaN(Number(score))) return '—'
  return Number(score).toFixed(3)
}

const formatSources = (sources) => {
  if (!Array.isArray(sources) || sources.length === 0) return '—'
  if (sources.length <= 2) return sources.join(', ')
  return `${sources.slice(0, 2).join(', ')} +${sources.length - 2}`
}

export const AuditLogPanel = () => {
  const [limit, setLimit] = useState(100)
  const [enabled, setEnabled] = useState(false)
  const [path, setPath] = useState('')
  const [entries, setEntries] = useState([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const data = await getRetrievalAudit(limit)
      setEnabled(Boolean(data.enabled))
      setPath(data.path || '')
      setEntries(data.entries || [])
    } catch (e) {
      setError(e.message)
      setEntries([])
    } finally {
      setLoading(false)
    }
  }, [limit])

  useEffect(() => {
    load()
  }, [load])

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Retrieval audit log</h1>
          <p className="text-sm text-slate-600 mt-1">
            Recent search and retrieval events (query hashes and source filenames only — not full passage text).
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          <label className="text-sm text-slate-600 flex items-center gap-2">
            Show
            <select
              value={limit}
              onChange={(e) => setLimit(Number(e.target.value))}
              className="border border-slate-300 rounded-lg px-2 py-1 text-sm"
            >
              <option value={50}>50</option>
              <option value={100}>100</option>
              <option value={200}>200</option>
            </select>
          </label>
          <Button type="button" variant="outline" size="sm" disabled={loading} onClick={load}>
            {loading ? 'Loading…' : 'Refresh'}
          </Button>
        </div>
      </div>
      <LogStatus />
      {!enabled && (
        <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-3" role="status">
          Retrieval audit is disabled. Set <code className="text-xs bg-amber-100 px-1 rounded">RETRIEVAL_AUDIT_ENABLED=true</code> in server config and restart the API to record new entries.
        </p>
      )}
      {path && (
        <p className="text-xs text-slate-500 font-mono">Log file: {path}</p>
      )}
      {error && (
        <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3" role="alert">
          {error}
        </p>
      )}
      {loading && entries.length === 0 ? (
        <p className="text-sm text-slate-500">Loading audit entries…</p>
      ) : entries.length === 0 ? (
        <p className="text-sm text-slate-600 bg-slate-50 border border-slate-200 rounded-lg p-4">
          No audit entries yet. Run a search or MCP retrieval after audit logging is enabled.
        </p>
      ) : (
        <div className="border border-slate-200 rounded-xl overflow-x-auto bg-white">
          <table className="min-w-full text-sm">
            <thead className="bg-slate-50 text-left text-xs font-semibold text-slate-600 uppercase tracking-wide">
              <tr>
                <th className="px-4 py-3">Time</th>
                <th className="px-4 py-3">Tool</th>
                <th className="px-4 py-3">Status</th>
                <th className="px-4 py-3">Results</th>
                <th className="px-4 py-3">Top score</th>
                <th className="px-4 py-3">Query hash</th>
                <th className="px-4 py-3">Sources</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100">
              {[...entries].reverse().map((row, index) => (
                <tr key={`${row.ts}-${row.query_sha256_16}-${index}`} className="text-slate-800">
                  <td className="px-4 py-2.5 whitespace-nowrap text-xs text-slate-600">
                    {formatTimestamp(row.ts)}
                  </td>
                  <td className="px-4 py-2.5 font-mono text-xs">{row.tool || '—'}</td>
                  <td className="px-4 py-2.5">
                    <span
                      className={`text-xs px-1.5 py-0.5 rounded ${
                        row.status === 'ok'
                          ? 'bg-emerald-100 text-emerald-800'
                          : 'bg-slate-100 text-slate-700'
                      }`}
                    >
                      {row.status || '—'}
                    </span>
                  </td>
                  <td className="px-4 py-2.5 tabular-nums">{row.result_count ?? '—'}</td>
                  <td className="px-4 py-2.5 tabular-nums">{formatScore(row.top_score)}</td>
                  <td className="px-4 py-2.5 font-mono text-xs text-slate-500">
                    {row.query_sha256_16 || '—'}
                  </td>
                  <td className="px-4 py-2.5 text-xs text-slate-600 max-w-[200px] truncate" title={
                    Array.isArray(row.sources) ? row.sources.join(', ') : ''
                  }>
                    {formatSources(row.sources)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}
