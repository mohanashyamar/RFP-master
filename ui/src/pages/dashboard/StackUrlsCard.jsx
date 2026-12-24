import PropTypes from 'prop-types'
import { useQuery } from '@tanstack/react-query'
import { requestJson } from '../../lib/api-client'

const copyToClipboard = async (text) => {
  if (!text) return
  await navigator.clipboard.writeText(text)
}

function UrlRow({ label, value }) {
  if (!value) return null
  return (
    <div className="flex flex-col sm:flex-row sm:items-center gap-1 sm:gap-3 py-2 border-b border-slate-100 last:border-0">
      <span className="text-xs font-medium text-slate-500 uppercase tracking-wide sm:w-28 shrink-0">
        {label}
      </span>
      <code className="text-xs text-slate-800 break-all flex-1 font-mono">{value}</code>
      <button
        type="button"
        onClick={() => copyToClipboard(value)}
        className="text-xs text-indigo-600 hover:text-indigo-800 shrink-0"
        aria-label={`Copy ${label} URL`}
      >
        Copy
      </button>
    </div>
  )
}

UrlRow.propTypes = {
  label: PropTypes.string.isRequired,
  value: PropTypes.string,
}

const formatReachabilityStatus = (value) => {
  if (value === null) {
    return 'n/a'
  }
  return value ? 'ok' : 'fail'
}

const formatReachabilityLine = (reach) =>
  Object.entries(reach)
    .map(([key, value]) => `${key}=${formatReachabilityStatus(value)}`)
    .join(', ')

export const StackUrlsCard = () => {
  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['dev-stack'],
    queryFn: () => requestJson('/api/dev/stack'),
    retry: false,
  })

  if (error) {
    return null
  }

  const publicUrls = data?.public_urls ?? data?.urls ?? {}
  const internal = data?.internal_urls ?? {}
  const worker = data?.worker_backend ?? {}
  const reach = data?.reachability ?? {}
  const allocations = data?.allocations ?? []
  const hasBumps = allocations.some((a) => a.requested !== a.actual)

  return (
    <section
      className="bg-white border border-slate-200 rounded-xl p-5"
      aria-label="Stack URLs"
    >
      <div className="flex items-center justify-between mb-4">
        <h3 className="text-sm font-semibold text-slate-800">Stack URLs</h3>
        <button
          type="button"
          onClick={() => refetch()}
          disabled={isLoading}
          className="text-xs text-indigo-500 hover:text-indigo-700 disabled:opacity-40"
        >
          Refresh
        </button>
      </div>
      {hasBumps && (
        <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 mb-3">
          Some host ports were auto-adjusted. Use the URLs below (not defaults in docs).
        </p>
      )}
      {isLoading && <p className="text-xs text-slate-500">Loading stack URLs…</p>}
      {!isLoading && data && (
        <div className="space-y-4">
          <div>
            <p className="text-xs font-semibold text-slate-600 mb-1">Open in browser</p>
            <UrlRow label="Studio" value={publicUrls.ui} />
            <UrlRow label="API" value={publicUrls.api} />
            <UrlRow label="MCP" value={publicUrls.mcp} />
            <UrlRow label="Vector database" value={publicUrls.chroma} />
          </div>
          <details className="text-xs">
            <summary className="cursor-pointer text-slate-600 font-medium">
              Worker / backend (Docker network)
            </summary>
            <div className="mt-2 pl-1">
              <UrlRow label="Vector database" value={internal.chroma} />
              <UrlRow label="Redis" value={internal.redis} />
              {Object.entries(internal)
                .filter(([key]) => key.startsWith('model-server-'))
                .map(([serverId, url]) => (
                  <UrlRow key={serverId} label={serverId} value={url} />
                ))}
              <UrlRow label="Worker HC" value={internal.ingest_worker_health} />
              {worker.note && (
                <p className="text-slate-500 mt-2">{worker.note}</p>
              )}
              {Object.keys(reach).length > 0 && (
                <p className="text-slate-500 mt-2">
                  Reachability: {formatReachabilityLine(reach)}
                </p>
              )}
            </div>
          </details>
        </div>
      )}
    </section>
  )
}
