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
