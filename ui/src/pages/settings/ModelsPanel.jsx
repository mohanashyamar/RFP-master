import { useMemo, useState } from 'react'
import { Badge } from '../../components/ui/badge'
import { Button } from '../../components/ui/button'
import { useLocalModels, useModelActions, useOfflineCatalog } from '../../hooks/useLocalModels'

const roleLabel = (role) => {
  if (role === 'embedding') return 'Embedding'
  if (role === 'rerank') return 'Reranker'
  return role || 'Model'
}

const subtitleFor = (model) => {
  const parts = [roleLabel(model.role)]
  if (model.tier) parts.push(model.tier)
  return parts.join(' · ')
}

export const ModelsPanel = () => {
  const { data: catalog, isLoading, error, refetch, isFetching } = useOfflineCatalog()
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

  const models = catalog || []
  const busy = download.isPending || uninstall.isPending
  const downloadingId = download.isPending ? download.variables : null

  const isInstalled = (model) =>
    Boolean(model.installed) || installedSet.has(model.id)

  const handleDownload = async (modelId) => {
    setActiveId(modelId)
    try {
      await download.mutateAsync(modelId)
    } finally {
      setActiveId(null)
    }
  }

  const handleUninstall = async (model) => {
    if (!globalThis.confirm(`Remove "${model.id}" from local storage?`)) return
    setActiveId(model.id)
    try {
      await uninstall.mutateAsync(model.id)
    } finally {
      setActiveId(null)
    }
  }

  const handleRefresh = () => {
    refetch()
    refresh()
  }

  return (
    <div className="space-y-6">
      <div className="flex items-start justify-between gap-4">
        <div>
          <h1 className="text-xl font-semibold text-slate-900">Local models</h1>
          <p className="text-sm text-slate-600 mt-1">
            Download embedding and reranker models for offline Search Stacks. Downloads may take several minutes.
          </p>
        </div>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={isFetching || busy}
          onClick={handleRefresh}
        >
          {isFetching ? 'Refreshing…' : 'Refresh'}
        </Button>
      </div>
      {error && (
        <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3" role="alert">
          {error.message}
        </p>
      )}
      {isLoading ? (
        <p className="text-sm text-slate-500">Loading catalog…</p>
      ) : models.length === 0 ? (
        <p className="text-sm text-slate-500">No offline models in catalog.</p>
      ) : (
        <ul className="border border-slate-200 rounded-xl bg-white divide-y divide-slate-100">
          {models.map((model) => {
            const installed = isInstalled(model)
            const isActive = activeId === model.id
            const isDownloading = downloadingId === model.id
            return (
              <li key={model.id} className="px-4 py-4 space-y-2">
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="font-medium text-slate-900 font-mono text-sm truncate">{model.id}</p>
                    <p className="text-xs text-slate-500 mt-0.5">{subtitleFor(model)}</p>
                    {model.label && model.label !== model.id.split('/').pop() && (
                      <p className="text-xs text-slate-600 mt-0.5">{model.label}</p>
                    )}
                  </div>
                  {installed ? (
                    <Badge variant="success">Installed</Badge>
                  ) : (
                    <Badge variant="outline">Not installed</Badge>
                  )}
                </div>
                {isDownloading && (
                  <div
                    className="h-1.5 w-full bg-slate-100 rounded-full overflow-hidden"
                    role="progressbar"
                    aria-label="Downloading model"
                  >
                    <div className="h-full w-1/3 bg-indigo-500 rounded-full animate-pulse" />
                  </div>
                )}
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
                      {isActive && uninstall.isPending ? 'Removing…' : 'Uninstall'}
                    </Button>
                  ) : (
                    <Button
                      type="button"
                      size="sm"
                      disabled={busy}
                      onClick={() => handleDownload(model.id)}
                    >
                      {isDownloading ? 'Downloading…' : 'Download'}
                    </Button>
                  )}
                </div>
              </li>
            )
          })}
        </ul>
      )}
    </div>
  )
}
