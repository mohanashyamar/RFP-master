import PropTypes from 'prop-types'
import { useQuery } from '@tanstack/react-query'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { listModelsForRole } from '../../studio/model-catalog-api'

const roleLabel = (role) => {
  if (role === 'embedding') return 'Embedding'
  if (role === 'rerank') return 'Reranker'
  if (role === 'chat') return 'Chat'
  return role || 'Model'
}

const modelStatusLabel = (model) => {
  if (model.status === 'cloud_byok') return 'Cloud (BYOK)'
  if (model.role === 'chat') return 'Available'
  if (model.installed) return 'On server'
  return 'Not configured'
}

const modelBadgeVariant = (model, role) => {
  if (model.status === 'cloud_byok') return 'outline'
  if (model.installed || role === 'chat') return 'success'
  return 'outline'
}

const subtitleFor = (model) => {
  const parts = [roleLabel(model.role)]
  if (model.tier) parts.push(model.tier)
  if (model.provider) parts.push(model.provider)
  return parts.join(' · ')
}

const fetchRoleCatalog = async (role) => {
  const res = await listModelsForRole(role, { source: 'offline' })
  return (res.models || []).map((m) => ({ ...m, role: m.role || role }))
}

export const ModelCatalogList = ({ role }) => {
  const { data: models, isLoading, error, refetch, isFetching } = useQuery({
    queryKey: ['model-catalog', role],
    queryFn: () => fetchRoleCatalog(role),
  })

  if (isLoading) {
    return <p className="text-sm text-slate-500">Loading {roleLabel(role)} models…</p>
  }
  if (error) {
    return (
      <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3" role="alert">
        {error.message}
      </p>
    )
  }
  if (!models?.length) {
    return <p className="text-sm text-slate-500">No {roleLabel(role).toLowerCase()} models in catalog.</p>
  }

  return (
    <div className="space-y-2">
      <div className="flex justify-end">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={isFetching}
          onClick={() => refetch()}
        >
          {isFetching ? 'Refreshing…' : 'Refresh'}
        </Button>
      </div>
      <ul className="border border-slate-200 rounded-xl bg-white divide-y divide-slate-100">
        {models.map((model) => (
          <li key={model.id} className="px-4 py-4">
            <div className="flex items-start justify-between gap-3">
              <div className="min-w-0">
                <p className="font-medium text-slate-900 text-sm truncate">
                  {model.label || model.id.split('/').pop()}
                </p>
                <p className="text-xs text-slate-500 mt-0.5 font-mono truncate">{model.id}</p>
                <p className="text-xs text-slate-500 mt-0.5">{subtitleFor(model)}</p>
              </div>
              <Badge variant={modelBadgeVariant(model, role)}>
                {modelStatusLabel(model)}
              </Badge>
            </div>
          </li>
        ))}
      </ul>
    </div>
  )
}

ModelCatalogList.propTypes = {
  role: PropTypes.oneOf(['embedding', 'rerank', 'chat']).isRequired,
}
