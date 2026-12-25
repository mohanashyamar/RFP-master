import { fetchWithAuthRetry } from '../lib/api-client'

const enc = (val) => encodeURIComponent(String(val || ''))

const jsonRequest = async (url, { method = 'GET', body, orgId } = {}) => {
  const headers = orgId ? { 'X-Org-Id': orgId } : {}
  const init = { method, headers }
  if (body !== undefined) {
    init.body = JSON.stringify(body)
  }
  const res = await fetchWithAuthRetry({ url, init, includeJson: body !== undefined })
  return res.json()
}

export const listEvalDatasets = (projectId, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/eval/datasets`, { orgId })

export const createEvalDataset = (projectId, payload, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/eval/datasets`, {
    method: 'POST',
    body: payload,
    orgId,
  })

export const getEvalDataset = (projectId, datasetId, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/eval/datasets/${enc(datasetId)}`, { orgId })

export const deleteEvalDataset = (projectId, datasetId, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/eval/datasets/${enc(datasetId)}`, {
    method: 'DELETE',
    orgId,
  })

export const addEvalDatasetItems = (projectId, datasetId, items, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/eval/datasets/${enc(datasetId)}/items`, {
    method: 'POST',
    body: { items },
    orgId,
  })

export const deleteEvalDatasetItem = (projectId, datasetId, itemId, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/eval/datasets/${enc(datasetId)}/items/${enc(itemId)}`, {
    method: 'DELETE',
    orgId,
  })

export const triggerEvalRun = (projectId, datasetId, options = {}, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/eval/datasets/${enc(datasetId)}/runs`, {
    method: 'POST',
    body: options,
    orgId,
  })

export const listEvalRuns = (projectId, { datasetId, limit = 30 } = {}, orgId) => {
  const params = new URLSearchParams()
  if (datasetId) params.set('dataset_id', datasetId)
  if (limit) params.set('limit', String(limit))
  const qs = params.toString()
  return jsonRequest(`/api/projects/${enc(projectId)}/eval/runs${qs ? `?${qs}` : ''}`, { orgId })
}

export const getEvalRun = (projectId, runId, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/eval/runs/${enc(runId)}`, { orgId })
