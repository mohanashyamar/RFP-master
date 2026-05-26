import PropTypes from 'prop-types'
import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { BENCH_INGEST_DONE_EVENT } from '../bench/events'
import { useInferenceStack } from '../context/InferenceStackContext'
import { requestJson } from '../lib/api-client'
import { benchHealth, benchStatus } from '../studio/bench-api'
import { InferenceStackBanner } from './settings/InferenceStackBanner'
import { OrganizationsPanel } from './dashboard/OrganizationsPanel'

function formatChunkCount(chunkCount) {
  if (chunkCount == null) return '—'
  return chunkCount.toLocaleString()
}

function StatusPill({ ok }) {
  return (
    <span className={`inline-flex items-center gap-1 text-xs font-medium px-2 py-0.5 rounded-full ${
      ok ? 'bg-green-50 text-green-700' : 'bg-red-50 text-red-600'
    }`}>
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

function Dashboard({ playgroundMode = false }) {
  const { cfg: config } = useInferenceStack()

  const { data, isLoading, error, refetch } = useQuery({
    queryKey: ['dashboard-status', playgroundMode],
    queryFn: async () => {
      if (playgroundMode) {
        const [h, s] = await Promise.all([benchHealth(), benchStatus().catch(() => null)])
        return { health: h, status: s }
      }
      const [h, s] = await Promise.all([
        requestJson('/api/health'),
        requestJson('/api/status').catch(() => null),
      ])
      return { health: h, status: s }
    },
    refetchInterval: 30_000,
  })

  const health = data?.health ?? null
  const status = data?.status ?? null
  const loading = isLoading
  const loadError = error
    ? 'Cannot reach API. Make sure the server is running: python app.py start'
    : null

  useEffect(() => {
    if (!playgroundMode) return undefined
    const onIngestDone = () => refetch()
    globalThis.addEventListener(BENCH_INGEST_DONE_EVENT, onIngestDone)
    return () => globalThis.removeEventListener(BENCH_INGEST_DONE_EVENT, onIngestDone)
  }, [playgroundMode, refetch])

  const apiOk  = health?.status === 'ok' || health?.status === 'degraded'
  const dbOk   = Boolean(health?.db_ready)
  const llmSet = Boolean(config?.LLM_PROVIDER && config?.LLM_MODEL)

  return (
    <div className="space-y-6">
      {/* Refresh bar */}
      <div className="flex items-center justify-between">
        <h2 className="text-base font-semibold text-slate-800">
          {playgroundMode ? 'Playground status' : 'System Status'}
        </h2>
        <button
          onClick={() => refetch()}
          disabled={loading}
          className="text-xs text-indigo-500 hover:text-indigo-700 disabled:opacity-40 flex items-center gap-1"
        >
          <svg className={`w-3.5 h-3.5 ${loading ? 'animate-spin' : ''}`} fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M4 4v5h.582m15.356 2A8.001 8.001 0 004.582 9m0 0H9m11 11v-5h-.581m0 0a8.003 8.003 0 01-15.357-2m15.357 2H15" />
          </svg>
          Refresh
        </button>
      </div>

      {loadError && (
        <div className="bg-red-50 border border-red-200 rounded-lg px-4 py-3 text-sm text-red-700">
          {loadError}
        </div>
      )}

      {/* Stat cards */}
      <div className="grid grid-cols-2 gap-4">
        <StatCard label="API Server"    value={health?.status ?? 'offline'} ok={apiOk} />
        <StatCard
          label={playgroundMode ? 'Playground index' : 'Vector DB'}
          value={health?.db_ready ? 'ready' : 'not loaded'}
          ok={dbOk}
        />
        <StatCard
          label={playgroundMode ? 'Playground chunks' : 'Knowledge Base'}
          value={formatChunkCount(status?.chunk_count)}
          sub={playgroundMode ? 'vector_db/_bench' : 'chunks indexed'}
          ok={dbOk && (status?.chunk_count ?? 0) > 0}
        />
        <StatCard
          label="Answer Generation"
          value={llmSet ? (config.LLM_PROVIDER + ' / ' + config.LLM_MODEL) : 'Not configured'}
          sub={llmSet ? 'Ready to generate answers' : 'Set provider in Settings'}
          ok={llmSet}
        />
      </div>

      {config && <InferenceStackBanner cfg={config} />}

      {!playgroundMode && <OrganizationsPanel />}

      {/* Indexed documents */}
      {status?.source_files?.length > 0 && (
        <div className="bg-white border border-slate-200 rounded-xl p-5">
          <p className="text-xs font-medium text-slate-500 uppercase tracking-wide mb-3">
            Indexed Documents ({status.source_files.length})
          </p>
          <ul className="space-y-1.5 max-h-64 overflow-y-auto">
            {status.source_files.map(src => (
              <li key={src} className="flex items-center gap-2 text-sm text-slate-700">
                <svg className="w-3.5 h-3.5 text-slate-400 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                  <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
                </svg>
                {src}
              </li>
            ))}
          </ul>
        </div>
      )}

      {/* Quick-start hint */}
      {!loading && !apiOk && (
        <div className="bg-amber-50 border border-amber-200 rounded-xl p-5 text-sm text-amber-800">
          <p className="font-semibold mb-1">API server is not running</p>
          <p className="text-xs">Run <code className="font-mono bg-amber-100 px-1 rounded">python app.py start</code> from the project root, then refresh.</p>
        </div>
      )}
      {!loading && apiOk && !dbOk && (
        <div className="bg-amber-50 border border-amber-200 rounded-xl p-5 text-sm text-amber-800">
          <p className="font-semibold mb-1">Playground vector store not loaded</p>
          <p className="text-xs">
            Check API logs or restart the server. After models load, use <strong>Playground corpus</strong> to upload and Ingest.
          </p>
        </div>
      )}
      {!loading && apiOk && dbOk && (status?.chunk_count ?? 0) === 0 && playgroundMode && (
        <div className="bg-amber-50 border border-amber-200 rounded-xl p-5 text-sm text-amber-800">
          <p className="font-semibold mb-1">Playground index is empty</p>
          <p className="text-xs">Upload sample files on <strong>Playground corpus</strong>, then click <strong>Ingest</strong>.</p>
        </div>
      )}
    </div>
  )
}

Dashboard.propTypes = {
  playgroundMode: PropTypes.bool,
}

export default Dashboard
