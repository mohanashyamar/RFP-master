import { parseApiDetail } from './api-errors'
import { consumeGenerateStream } from './stream-generate'

const BASE = ''

const request = async (path, options = {}) => {
  const res = await fetch(`${BASE}${path}`, {
    headers: { 'Content-Type': 'application/json', ...(options.headers || {}) },
    ...options,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(parseApiDetail(err.detail))
  }
  return res.json()
}
export const getStructure = () => request('/api/workspace/structure')

export const createStructureNode = (body) =>
  request('/api/workspace/structure/nodes', { method: 'POST', body: JSON.stringify(body) })

export const updateStructureNode = (nodeId, body) =>
  request(`/api/workspace/structure/nodes/${encodeURIComponent(nodeId)}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })

export const moveStructureNode = (nodeId, body) =>
  request(`/api/workspace/structure/nodes/${encodeURIComponent(nodeId)}/move`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const deleteStructureNode = (nodeId, { cascade = false, hardProject = false } = {}) => {
  const params = new URLSearchParams()
  if (cascade) params.set('cascade', 'true')
  if (hardProject) params.set('hard_project', 'true')
  const query = params.toString()
  const suffix = query ? `?${query}` : ''
  return request(
    `/api/workspace/structure/nodes/${encodeURIComponent(nodeId)}${suffix}`,
    { method: 'DELETE' },
  )
}

export const getStorageProfiles = () => request('/api/workspace/storage-profiles')

export const patchOrganization = (body) =>
  request('/api/workspace/organization', { method: 'PATCH', body: JSON.stringify(body) })

export const scopedSearch = (body) =>
  request('/api/workspace/search', { method: 'POST', body: JSON.stringify(body) })

export const scopedGenerateStream = (body, handlers, options = {}) =>
  consumeGenerateStream('/api/workspace/generate/stream', body, handlers, options)

export const deleteProject = (projectId, hard = false) => {
  const qs = hard ? '?hard=true' : ''
  return request(`/api/projects/${encodeURIComponent(projectId)}${qs}`, { method: 'DELETE' })
}
