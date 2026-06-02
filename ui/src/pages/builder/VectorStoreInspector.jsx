import { useQuery } from '@tanstack/react-query'
import { fetchCapabilities } from '../../studio/api'

const statusLabel = (chroma) => {
  if (!chroma?.configured) return { text: 'Not configured', ok: false }
  if (chroma.reachable) return { text: 'Reachable', ok: true }
  return { text: 'Unreachable', ok: false }
}

export const VectorStoreInspector = () => {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['environment', 'capabilities'],
    queryFn: fetchCapabilities,
    staleTime: 30_000,
  })
  const chroma = data?.chroma
  const status = statusLabel(chroma)
  return (
    <div className="p-4 space-y-4">
      <p className="text-sm">
        <span className="font-medium text-slate-700">Vector database: </span>
        <span className="text-slate-600">Chroma (HTTP server)</span>
      </p>
      <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2 text-sm">
        <p className="font-medium text-slate-800">Chroma server</p>
        <p className="text-xs text-slate-500">
          Embeddings are stored on the Chroma HTTP service configured via{' '}
          <code className="text-slate-600">CHROMA_HOST</code> and{' '}
          <code className="text-slate-600">CHROMA_PORT</code> on the API host (not a local path).
        </p>
        {isLoading && <p className="text-slate-500 text-xs">Loading deployment info…</p>}
        {isError && (
          <p className="text-red-700 text-xs" role="alert">
            Could not load server status from the API.
          </p>
        )}
        {!isLoading && !isError && chroma && (
          <>
            <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
              <dt className="text-slate-500">Endpoint</dt>
              <dd className="font-mono text-slate-800 break-all">
                {chroma.configured ? chroma.endpoint : 'CHROMA_HOST not set'}
              </dd>
              <dt className="text-slate-500">Status</dt>
              <dd>
                <span
                  className={
                    status.ok
                      ? 'text-emerald-700 font-medium'
                      : 'text-amber-800 font-medium'
                  }
                >
                  {status.text}
                </span>
              </dd>
            </dl>
            {!chroma.configured && (
              <p className="text-xs text-amber-800">
                Set environment variables on the API and ingest worker, then restart services.
              </p>
            )}
          </>
        )}
      </div>
    </div>
  )
}
