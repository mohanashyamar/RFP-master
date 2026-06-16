import PropTypes from 'prop-types'
import { useQuery } from '@tanstack/react-query'
import { fetchCapabilities } from '../../studio/api'

const statusLabel = (block) => {
  if (!block?.configured) return { text: 'Not configured', ok: false }
  if (block.reachable) return { text: 'Reachable', ok: true }
  return { text: 'Unreachable', ok: false }
}

const BackendPanel = ({ title, description, block, extraRows = [] }) => {
  const status = statusLabel(block)
  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2 text-sm">
      <p className="font-medium text-slate-800">{title}</p>
      {description && <p className="text-xs text-slate-500">{description}</p>}
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1 text-xs">
        <dt className="text-slate-500">Status</dt>
        <dd>
          <span className={status.ok ? 'text-emerald-700 font-medium' : 'text-amber-800 font-medium'}>
            {status.text}
          </span>
        </dd>
        {extraRows.map((row) => (
          <span key={row.label} className="contents">
            <dt className="text-slate-500">{row.label}</dt>
            <dd className="font-mono text-slate-800 break-all">{row.value}</dd>
          </span>
        ))}
      </dl>
    </div>
  )
}

BackendPanel.propTypes = {
  title: PropTypes.string.isRequired,
  description: PropTypes.string,
  block: PropTypes.shape({
    configured: PropTypes.bool,
    reachable: PropTypes.bool,
  }),
  extraRows: PropTypes.arrayOf(
    PropTypes.shape({
      label: PropTypes.string.isRequired,
      value: PropTypes.oneOfType([PropTypes.string, PropTypes.number]).isRequired,
    }),
  ),
}

BackendPanel.defaultProps = {
  description: '',
  block: null,
  extraRows: [],
}

export const VectorStoreInspector = () => {
  const { data, isLoading, isError } = useQuery({
    queryKey: ['environment', 'capabilities'],
    queryFn: fetchCapabilities,
    staleTime: 30_000,
  })
  const chroma = data?.chroma
  const pgvector = data?.pgvector
  const qdrant = data?.qdrant
  const activeBackend = data?.active_backend || 'pgvector'

  return (
    <div className="p-4 space-y-4">
      <p className="text-sm">
        <span className="font-medium text-slate-700">Active vector backend: </span>
        <span className="text-slate-600 capitalize">{activeBackend}</span>
      </p>
      {isLoading && <p className="text-slate-500 text-xs">Loading deployment info…</p>}
      {isError && (
        <p className="text-red-700 text-xs" role="alert">
          Could not load server status from the API.
        </p>
      )}
      {!isLoading && !isError && (
        <div className="space-y-3">
          <BackendPanel
            title="PostgreSQL (pgvector)"
            description="Default vector engine. Requires PGVECTOR_DSN and alembic_vector migrations."
            block={pgvector}
            extraRows={[
              { label: 'HNSW index', value: pgvector?.hnsw_index ? 'present' : 'missing' },
            ]}
          />
          <BackendPanel
            title="Chroma server"
            description="HTTP Chroma via CHROMA_HOST and CHROMA_PORT."
            block={chroma}
            extraRows={[
              {
                label: 'Endpoint',
                value: chroma?.configured ? chroma.endpoint : 'CHROMA_HOST not set',
              },
            ]}
          />
          <BackendPanel
            title="Qdrant"
            description="Optional secondary backend via QDRANT_URL."
            block={qdrant}
          />
        </div>
      )}
    </div>
  )
}
