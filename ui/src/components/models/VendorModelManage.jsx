import PropTypes from 'prop-types'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { Badge } from '../ui/badge'
import { Button } from '../ui/button'
import {
  activateModel,
  deactivateModel,
  deleteModel,
  getModelProgress,
  listAdminModels,
  triggerModelDownload,
} from '../../studio/model-catalog-api'

const FILTER_TABS = [
  { id: 'all', label: 'All' },
  { id: 'local', label: 'Local' },
  { id: 'cloud_api', label: 'Cloud API' },
]

const statusVariant = (status) => {
  if (status === 'active') return 'success'
  if (status === 'failed') return 'outline'
  if (status === 'downloading' || status === 'pending') return 'outline'
  return 'outline'
}

const getModelDeployment = (model) => {
  const cloud = String(model.cloud_inference_provider || '').trim()
  const local = Boolean(model.local_dir)
  if (cloud && !local) return 'cloud_api'
  if (cloud && local) return 'hybrid'
  return 'local'
}

const deploymentLabel = (deployment) => {
  if (deployment === 'cloud_api') return 'Cloud API'
  if (deployment === 'hybrid') return 'Local + Cloud'
  return 'Local'
}

const ProgressBar = ({ pct }) => (
  <div className="w-full h-2 bg-slate-100 rounded-full overflow-hidden" aria-hidden="true">
    <div className="h-full bg-indigo-600 transition-all" style={{ width: `${Math.max(0, Math.min(100, pct))}%` }} />
  </div>
)

ProgressBar.propTypes = {
  pct: PropTypes.number.isRequired,
}

const formatCatalogError = (error) => {
  const message = error?.message || 'Request failed'
  if (message.includes('Platform admin credentials required')) {
    return (
      'Vendor platform sign-in is required for the global model catalog. Sign out, then sign in at '
      + '/login/vendor using admin@vendor.local (not your organization account).'
    )
  }
  return message
}

export const VendorModelManage = ({ modelClassFilter = null }) => {
  const queryClient = useQueryClient()
  const [actionError, setActionError] = useState('')
  const [busyId, setBusyId] = useState('')
  const [deploymentFilter, setDeploymentFilter] = useState('all')

  const { data, isLoading, error, refetch, isFetching } = useQuery({
    queryKey: ['admin-model-catalog', modelClassFilter],
    queryFn: () => listAdminModels({ modelClass: modelClassFilter || undefined }),
    refetchInterval: (query) => {
      const models = query.state.data?.models || []
      const inFlight = models.some((m) => ['pending', 'downloading'].includes(m.status))
      return inFlight ? 3000 : false
    },
  })

  const models = data?.models || []

  const visibleModels = useMemo(() => {
    if (deploymentFilter === 'all') return models
    return models.filter((model) => getModelDeployment(model) === deploymentFilter)
  }, [deploymentFilter, models])

  const invalidate = useCallback(() => {
    queryClient.invalidateQueries({ queryKey: ['admin-model-catalog'] })
  }, [queryClient])

  const runAction = async (modelId, action) => {
    setBusyId(modelId)
    setActionError('')
    try {
      await action()
      invalidate()
    } catch (err) {
      setActionError(err?.message || 'Action failed')
    } finally {
      setBusyId('')
    }
  }

  useEffect(() => {
    const pending = models.filter((m) => m.status === 'downloading' || m.status === 'pending')
    if (!pending.length) return undefined
    const timer = setInterval(async () => {
      await Promise.all(pending.map((m) => getModelProgress(m.id).catch(() => null)))
      invalidate()
    }, 3000)
    return () => clearInterval(timer)
  }, [models, invalidate])

  if (isLoading) {
    return <p className="text-sm text-slate-500">Loading catalog…</p>
  }
  if (error) {
    return (
      <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3" role="alert">
        {formatCatalogError(error)}
      </p>
    )
  }

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <nav className="flex flex-wrap gap-2" aria-label="Filter by deployment type">
          {FILTER_TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setDeploymentFilter(tab.id)}
              className={`px-3 py-1 text-xs rounded-md ${
                deploymentFilter === tab.id
                  ? 'bg-slate-800 text-white'
                  : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </nav>
        <Button type="button" variant="outline" size="sm" disabled={isFetching} onClick={() => refetch()}>
          {isFetching ? 'Refreshing…' : 'Refresh'}
        </Button>
      </div>
      {actionError && (
        <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3" role="alert">
          {actionError}
        </p>
      )}
      {!models.length && (
        <p className="text-sm text-slate-500">No models provisioned yet. Use Discover to add models from the Hub.</p>
      )}
      {models.length > 0 && !visibleModels.length && (
        <p className="text-sm text-slate-500">No models match this filter.</p>
      )}
      <div className="overflow-x-auto border border-slate-200 rounded-xl bg-white">
        <table className="min-w-full text-sm">
          <thead className="bg-slate-50 text-left text-xs uppercase text-slate-500">
            <tr>
              <th className="px-4 py-3 font-medium">Name</th>
              <th className="px-4 py-3 font-medium">Class</th>
              <th className="px-4 py-3 font-medium">Deployment</th>
              <th className="px-4 py-3 font-medium">Status</th>
              <th className="px-4 py-3 font-medium min-w-[120px]">Progress</th>
              <th className="px-4 py-3 font-medium">Actions</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-slate-100">
            {visibleModels.map((model) => {
              const deployment = getModelDeployment(model)
              const isApiOnly = deployment === 'cloud_api'
              const canDownload =
                !isApiOnly &&
                model.local_dir &&
                ['pending', 'failed', 'deactivated'].includes(model.status)
              const canActivate =
                model.status !== 'active' && (isApiOnly || (model.download_pct ?? 0) >= 100)
              const isBusy = busyId === model.id
              return (
                <tr key={model.id}>
                  <td className="px-4 py-3">
                    <p className="font-medium text-slate-900">{model.display_name}</p>
                    <p className="text-xs text-slate-500 font-mono truncate max-w-[240px]">{model.repo_id}</p>
                    {model.cloud_model_id && (
                      <p className="text-xs text-slate-500 font-mono truncate max-w-[240px]">
                        API: {model.cloud_model_id}
                      </p>
                    )}
                  </td>
                  <td className="px-4 py-3 text-slate-600">{model.model_class}</td>
                  <td className="px-4 py-3">
                    <Badge variant="outline">{deploymentLabel(deployment)}</Badge>
                  </td>
                  <td className="px-4 py-3">
                    <Badge variant={statusVariant(model.status)}>{model.status}</Badge>
                    {model.error_message && (
                      <p className="text-xs text-red-600 mt-1 max-w-[200px]">{model.error_message}</p>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    {isApiOnly ? (
                      <p className="text-xs text-slate-500">No download required</p>
                    ) : (
                      <>
                        <ProgressBar pct={model.download_pct ?? 0} />
                        <p className="text-xs text-slate-500 mt-1">{model.download_pct ?? 0}%</p>
                      </>
                    )}
                  </td>
                  <td className="px-4 py-3">
                    <div className="flex flex-wrap gap-1">
                      {isApiOnly ? (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled
                          title="Cloud API models do not require a download"
                        >
                          Download
                        </Button>
                      ) : (
                        canDownload && (
                          <Button
                            type="button"
                            size="sm"
                            variant="outline"
                            disabled={isBusy}
                            onClick={() => runAction(model.id, () => triggerModelDownload(model.id))}
                          >
                            Download
                          </Button>
                        )
                      )}
                      {canActivate && (
                        <Button
                          type="button"
                          size="sm"
                          disabled={isBusy}
                          onClick={() => runAction(model.id, () => activateModel(model.id))}
                        >
                          Activate
                        </Button>
                      )}
                      {model.status === 'active' && (
                        <Button
                          type="button"
                          size="sm"
                          variant="outline"
                          disabled={isBusy}
                          onClick={() => runAction(model.id, () => deactivateModel(model.id))}
                        >
                          Deactivate
                        </Button>
                      )}
                      <Button
                        type="button"
                        size="sm"
                        variant="ghost"
                        disabled={isBusy}
                        onClick={() => runAction(model.id, () => deleteModel(model.id, false))}
                      >
                        Delete
                      </Button>
                    </div>
                  </td>
                </tr>
              )
            })}
          </tbody>
        </table>
      </div>
    </div>
  )
}

VendorModelManage.propTypes = {
  modelClassFilter: PropTypes.string,
}
