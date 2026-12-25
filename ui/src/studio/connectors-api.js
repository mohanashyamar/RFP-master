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

export const listProjectConnectors = (projectId, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/connectors`, { orgId })

export const createProjectConnector = (projectId, payload, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/connectors`, {
    method: 'POST',
    body: payload,
    orgId,
  })

export const updateProjectConnector = (projectId, connectorId, payload, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/connectors/${enc(connectorId)}`, {
    method: 'PATCH',
    body: payload,
    orgId,
  })

export const deleteProjectConnector = (projectId, connectorId, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/connectors/${enc(connectorId)}`, {
    method: 'DELETE',
    orgId,
  })

export const testProjectConnector = (projectId, connectorId, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/connectors/${enc(connectorId)}/test`, {
    method: 'POST',
    orgId,
  })

export const syncProjectConnector = (projectId, connectorId, { fullSync = false } = {}, orgId) =>
  jsonRequest(`/api/projects/${enc(projectId)}/connectors/${enc(connectorId)}/sync`, {
    method: 'POST',
    body: { full_sync: Boolean(fullSync) },
    orgId,
  })

export const listProjectConnectorSyncs = (projectId, connectorId, { limit = 25 } = {}, orgId) =>
  jsonRequest(
    `/api/projects/${enc(projectId)}/connectors/${enc(connectorId)}/syncs?limit=${encodeURIComponent(String(limit))}`,
    { orgId },
  )
