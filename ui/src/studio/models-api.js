import { request } from './api'

export const listLocalModels = () => request('/api/models/local')

export const downloadModel = (modelId) =>
  request('/api/models/download', {
    method: 'POST',
    body: JSON.stringify({ model_id: modelId }),
  })

export const uninstallLocalModel = (modelId) =>
  request(`/api/models/local/${encodeURIComponent(modelId)}`, { method: 'DELETE' })
