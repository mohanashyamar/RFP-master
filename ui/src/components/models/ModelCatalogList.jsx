import PropTypes from 'prop-types'
import { useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import { useLocalModels, useModelActions } from '../../hooks/useLocalModels'
import { listBuilderModels } from '../../studio/builder-api'

const roleLabel = (role) => {
  if (role === 'embedding') return 'Embedding'
  if (role === 'rerank') return 'Reranker'
  if (role === 'chat') return 'Chat'
  return role || 'Model'
}

const modelStatusLabel = (role, installed) => {
  if (role === 'chat') return 'Available'
  if (installed) return 'Installed'
  return 'Not installed'
}

const subtitleFor = (model) => {
  const parts = [roleLabel(model.role)]
  if (model.tier) parts.push(model.tier)
  if (model.provider) parts.push(model.provider)
  return parts.join(' · ')
}

const fetchRoleCatalog = async (role) => {
  const res = await listBuilderModels(role, 'offline')
  return (res.models || []).map((m) => ({ ...m, role: m.role || role }))
}

export const ModelCatalogList = ({ role, allowDownload = true }) => {
  const { data: models, isLoading, error, refetch, isFetching } = useQuery({
    queryKey: ['model-catalog', role],
    queryFn: () => fetchRoleCatalog(role),
  })
  const { data: localData } = useLocalModels()
  const { download, uninstall, refresh } = useModelActions()
  const [activeId, setActiveId] = useState(null)
  const installedSet = useMemo(() => {
    const set = new Set()
    for (const m of localData?.models || []) {
      if (m.model_id) set.add(m.model_id)
    }
    return set
  }, [localData])
  const busy = download.isPending || uninstall.isPending
  const downloadingId = download.isPending ? download.variables : null
  const isInstalled = (model) =>
    Boolean(model.installed) || installedSet.has(model.id)
  const canInstall = allowDownload && role !== 'chat'

  const handleDownload = async (modelId) => {
    setActiveId(modelId)
    try {
      await download.mutateAsync(modelId)
      refetch()
      refresh()
    } finally {
      setActiveId(null)
    }
  }

  const handleUninstall = async (model) => {
    if (!globalThis.confirm(`Remove "${model.id}" from this deployment?`)) return
    setActiveId(model.id)
    try {
      await uninstall.mutateAsync(model.id)
      refetch()
      refresh()
    } finally {
      setActiveId(null)
    }
  }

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
          disabled={isFetching || busy}
          onClick={() => {
            refetch()
            refresh()
          }}
        >
          {isFetching ? 'Refreshing…' : 'Refresh'}
        </Button>
      </div>
      <ul className="border border-slate-200 rounded-xl bg-white divide-y divide-slate-100">
        {models.map((model) => {
          const installed = isInstalled(model)
          const isActive = activeId === model.id
          const isDownloading = downloadingId === model.id
          return (
            <li key={model.id} className="px-4 py-4 space-y-2">
              <div className="flex items-start justify-between gap-3">
                <div className="min-w-0">
                  <p className="font-medium text-slate-900 text-sm truncate">
                    {model.label || model.id.split('/').pop()}
                  </p>
                  <p className="text-xs text-slate-500 mt-0.5 font-mono truncate">{model.id}</p>
                  <p className="text-xs text-slate-500 mt-0.5">{subtitleFor(model)}</p>
                </div>
                <Badge variant={installed || role === 'chat' ? 'success' : 'outline'}>
                  {modelStatusLabel(role, installed)}
                </Badge>
              </div>
              {isDownloading && (
                <progress
                  className="h-1.5 w-full appearance-none overflow-hidden rounded-full bg-slate-100 [&::-webkit-progress-bar]:bg-slate-100 [&::-webkit-progress-value]:bg-indigo-500 [&::-webkit-progress-value]:rounded-full [&::-moz-progress-bar]:bg-indigo-500"
                  aria-label="Downloading model"
                  value={33}
                  max={100}
                />
              )}
              {canInstall && (
                <div className="flex gap-2">
                  {installed ? (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      disabled={busy}
                      onClick={() => handleUninstall(model)}
                      className="text-red-700 border-red-200 hover:bg-red-50"
                    >
                      {isActive && uninstall.isPending ? 'Removing…' : 'Remove'}
                    </Button>
                  ) : (
                    <Button
                      type="button"
                      size="sm"
                      disabled={busy}
                      onClick={() => handleDownload(model.id)}
                    >
                      {isDownloading ? 'Installing…' : 'Install on server'}
                    </Button>
                  )}
                </div>
              )}
            </li>
          )
        })}
      </ul>
    </div>
  )
}

ModelCatalogList.propTypes = {
  allowDownload: PropTypes.bool,
  role: PropTypes.oneOf(['embedding', 'rerank', 'chat']).isRequired,
}
