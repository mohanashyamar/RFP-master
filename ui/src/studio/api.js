import { parseApiDetail } from './api-errors'

const BASE = ''

export const request = async (path, options = {}) => {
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

export const fetchStacks = () => request('/api/projects/stacks')
export const fetchCapabilities = () => request('/api/environment/capabilities')
export const listProjects = () => request('/api/projects')
export const getProject = (id) => request(`/api/projects/${encodeURIComponent(id)}`)
export const createProject = (body) => request('/api/projects', { method: 'POST', body: JSON.stringify(body) })
export const updateProject = (id, body) => request(`/api/projects/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(body) })
export const duplicateProject = (id, body) => request(`/api/projects/${encodeURIComponent(id)}/duplicate`, { method: 'POST', body: JSON.stringify(body) })
export const setStack = (id, search_stack) => request(`/api/projects/${encodeURIComponent(id)}/stack`, { method: 'POST', body: JSON.stringify({ search_stack }) })
export const applyProject = (id) => request(`/api/projects/${encodeURIComponent(id)}/apply`, { method: 'POST' })
export const deleteProject = (id, hard = false) =>
  request(`/api/projects/${encodeURIComponent(id)}${hard ? '?hard=true' : ''}`, { method: 'DELETE' })
export const testSearch = (id, query, max_results = 5, filters = {}) => request(`/api/projects/${encodeURIComponent(id)}/test-search`, {
  method: 'POST',
  body: JSON.stringify({ query, max_results, ...filters }),
})

export const syncFolderConnector = (id, source_path, clean_first = false) => request(
  `/api/projects/${encodeURIComponent(id)}/connector/folder`,
  { method: 'POST', body: JSON.stringify({ source_path, clean_first }) },
)
export const exportProject = (id, app_name) => {
  const params = new URLSearchParams()
  if (app_name) params.set('app_name', app_name)
  const query = params.toString()
  const suffix = query ? `?${query}` : ''
  return request(`/api/projects/${encodeURIComponent(id)}/export${suffix}`, { method: 'POST' })
}
export const getMcpSnippet = (id) => request(`/api/projects/${encodeURIComponent(id)}/mcp-snippet`)
export const getManifestIt = (id) => request(`/api/projects/${encodeURIComponent(id)}/manifest`)
export const troubleshoot = (id, q) => request(`/api/projects/${encodeURIComponent(id)}/troubleshoot?q=${encodeURIComponent(q)}`)

export const fetchMetadataValues = (projectId, field) =>
  request(
    `/api/projects/${encodeURIComponent(projectId)}/metadata-values?field=${encodeURIComponent(field)}`,
  )

export const uploadIngestFiles = async (files, projectId = '') => {
  const form = new FormData()
  files.forEach((f) => form.append('files', f))
  const params = new URLSearchParams()
  if (projectId) params.set('project_id', projectId)
  const suffix = params.toString() ? `?${params}` : ''
  const res = await fetch(`/api/ingest/upload${suffix}`, { method: 'POST', body: form })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

export const startIngest = (clean_first = false, formats = null) => request('/api/ingest/start', {
  method: 'POST',
  body: JSON.stringify({ clean_first, formats }),
})

export const getIngestJob = () => request('/api/ingest/job')

export const listIngestFiles = (projectId = '') => {
  const params = new URLSearchParams()
  if (projectId) params.set('project_id', projectId)
  const query = params.toString()
  const suffix = query ? `?${query}` : ''
  return request(`/api/ingest/files${suffix}`)
}

export const previewFile = async (projectId, file) => {
  const form = new FormData()
  form.append('file', file)
  const res = await fetch(`/api/projects/${encodeURIComponent(projectId)}/preview`, { method: 'POST', body: form })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}
