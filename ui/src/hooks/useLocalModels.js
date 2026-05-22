import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { listBuilderModels } from '../studio/builder-api'
import { downloadModel, listLocalModels, uninstallLocalModel } from '../studio/models-api'

export const LOCAL_MODELS_KEY = ['models', 'local']
export const OFFLINE_CATALOG_KEY = ['models', 'offline-catalog']

const fetchOfflineCatalog = async () => {
  const [embed, rerank] = await Promise.all([
    listBuilderModels('embedding', 'offline'),
    listBuilderModels('rerank', 'offline'),
  ])
  const byId = new Map()
  for (const m of [...(embed.models || []), ...(rerank.models || [])]) {
    byId.set(m.id, m)
  }
  return Array.from(byId.values()).sort((a, b) =>
    String(a.id).localeCompare(String(b.id)),
  )
}

export const useOfflineCatalog = () =>
  useQuery({
    queryKey: OFFLINE_CATALOG_KEY,
    queryFn: fetchOfflineCatalog,
  })

export const useLocalModels = () =>
  useQuery({
    queryKey: LOCAL_MODELS_KEY,
    queryFn: listLocalModels,
  })

export const useModelActions = () => {
  const queryClient = useQueryClient()
  const refresh = () => {
    queryClient.invalidateQueries({ queryKey: LOCAL_MODELS_KEY })
    queryClient.invalidateQueries({ queryKey: OFFLINE_CATALOG_KEY })
  }

  const download = useMutation({
    mutationFn: downloadModel,
    onMutate: (modelId) => {
      const id = toast.loading(`Downloading ${modelId}…`)
      return { toastId: id }
    },
    onSuccess: (_, modelId, ctx) => {
      toast.dismiss(ctx?.toastId)
      toast.success(`${modelId} installed`)
      refresh()
    },
    onError: (err, modelId, ctx) => {
      toast.dismiss(ctx?.toastId)
      toast.error(err.message || `Failed to download ${modelId}`)
    },
  })

  const uninstall = useMutation({
    mutationFn: uninstallLocalModel,
    onSuccess: (_, modelId) => {
      toast.success(`${modelId} removed`)
      refresh()
    },
    onError: (err) => toast.error(err.message),
  })

  return { download, uninstall, refresh }
}
