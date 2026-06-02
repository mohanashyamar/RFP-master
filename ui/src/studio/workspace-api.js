import { requestJson } from '../lib/api-client'
import { consumeGenerateStream } from './stream-generate'

export { deleteProject } from './api'

export const getStructure = (orgId) => {
  const suffix = orgId ? `?org_id=${encodeURIComponent(orgId)}` : ''
  return requestJson(`/api/workspace/structure${suffix}`)
}

export const createStructureNode = (body) =>
  requestJson('/api/workspace/structure/nodes', { method: 'POST', body: JSON.stringify(body) })

export const updateStructureNode = (nodeId, body) =>
  requestJson(`/api/workspace/structure/nodes/${encodeURIComponent(nodeId)}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })

export const moveStructureNode = (nodeId, body) =>
  requestJson(`/api/workspace/structure/nodes/${encodeURIComponent(nodeId)}/move`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const detachStructureNode = (nodeId) =>
  requestJson(`/api/workspace/structure/nodes/${encodeURIComponent(nodeId)}/detach`, {
    method: 'POST',
    body: JSON.stringify({}),
  })

export const deleteStructureNode = (nodeId, { cascade = false, hardProject = false } = {}) => {
  const params = new URLSearchParams()
  if (cascade) params.set('cascade', 'true')
  if (hardProject) params.set('hard_project', 'true')
  const query = params.toString()
  const suffix = query ? `?${query}` : ''
  return requestJson(
    `/api/workspace/structure/nodes/${encodeURIComponent(nodeId)}${suffix}`,
    { method: 'DELETE' },
  )
}

export const getStorageProfiles = () => requestJson('/api/workspace/storage-profiles')

export const patchOrganization = (body) =>
  requestJson('/api/workspace/organization', { method: 'PATCH', body: JSON.stringify(body) })

export const scopedSearch = (body) =>
  requestJson('/api/workspace/search', { method: 'POST', body: JSON.stringify(body) })

export const scopedGenerateStream = (body, handlers, options = {}) =>
  consumeGenerateStream('/api/workspace/generate/stream', body, handlers, options)

export const fetchExplorerDocuments = ({ params, orgId }) => {
  const query = new URLSearchParams()
  Object.entries(params || {}).forEach(([key, value]) => {
    const text = String(value ?? '').trim()
    if (text) query.set(key, text)
  })
  if (orgId) {
    query.set('org_id', orgId)
  }
  const headers = orgId ? { 'X-Org-Id': orgId } : undefined
  return requestJson(`/api/workspace/explorer?${query.toString()}`, { headers })
}

export const deleteExplorerDocument = ({ projectId, source, orgId, removeUpload = false }) => {
  const query = new URLSearchParams({
    project_id: projectId,
    source,
    remove_upload: removeUpload ? 'true' : 'false',
  })
  if (orgId) {
    query.set('org_id', orgId)
  }
  const headers = orgId ? { 'X-Org-Id': orgId } : undefined
  return requestJson(`/api/workspace/explorer/documents?${query.toString()}`, {
    method: 'DELETE',
    headers,
  })
}

export const fetchExplorerFacets = ({ params, orgId }) => {
  const query = new URLSearchParams()
  Object.entries(params || {}).forEach(([key, value]) => {
    const text = String(value ?? '').trim()
    if (text) query.set(key, text)
  })
  if (orgId) {
    query.set('org_id', orgId)
  }
  const headers = orgId ? { 'X-Org-Id': orgId } : undefined
  return requestJson(`/api/workspace/explorer/facets?${query.toString()}`, { headers })
}
