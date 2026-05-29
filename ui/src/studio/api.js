import { requestForm, requestJson } from '../lib/api-client'

export { requestJson as request } from '../lib/api-client'

export const fetchStacks = () => requestJson('/api/projects/stacks')
export const fetchCapabilities = () => requestJson('/api/environment/capabilities')
export const listProjects = (orgId) => {
  const suffix = orgId ? `?org_id=${encodeURIComponent(orgId)}` : ''
  return requestJson(`/api/projects${suffix}`)
}
export const getProject = (id, options) =>
  requestJson(`/api/projects/${encodeURIComponent(id)}`, options)
export const createProject = (body) => requestJson('/api/projects', { method: 'POST', body: JSON.stringify(body) })
export const updateProject = (id, body) => requestJson(`/api/projects/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(body) })
export const duplicateProject = (id, body) => requestJson(`/api/projects/${encodeURIComponent(id)}/duplicate`, { method: 'POST', body: JSON.stringify(body) })
export const setStack = (id, search_stack) => requestJson(`/api/projects/${encodeURIComponent(id)}/stack`, { method: 'POST', body: JSON.stringify({ search_stack }) })
export const applyProject = (id) => requestJson(`/api/projects/${encodeURIComponent(id)}/apply`, { method: 'POST' })
export const startProject = (id) => requestJson(`/api/projects/${encodeURIComponent(id)}/start`, { method: 'POST' })
export const stopProject = (id) => requestJson(`/api/projects/${encodeURIComponent(id)}/stop`, { method: 'POST' })
export const getProjectRuntimeStatus = (id) =>
  requestJson(`/api/projects/${encodeURIComponent(id)}/runtime-status`)
export const searchProject = (id, body) =>
  requestJson(`/api/projects/${encodeURIComponent(id)}/search`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
export const generateProject = (id, body) =>
  requestJson(`/api/projects/${encodeURIComponent(id)}/generate`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
export const deleteProject = (id, hard = false) =>
  requestJson(`/api/projects/${encodeURIComponent(id)}${hard ? '?hard=true' : ''}`, { method: 'DELETE' })
export const testSearch = (id, query, max_results = 5, filters = {}) => requestJson(`/api/projects/${encodeURIComponent(id)}/test-search`, {
  method: 'POST',
  body: JSON.stringify({ query, max_results, ...filters }),
})

export const syncFolderConnector = (id, source_path, clean_first = false) => requestJson(
  `/api/projects/${encodeURIComponent(id)}/connector/folder`,
  { method: 'POST', body: JSON.stringify({ source_path, clean_first }) },
)
export const exportProject = (id, app_name) => {
  const params = new URLSearchParams()
  if (app_name) params.set('app_name', app_name)
  const query = params.toString()
  const suffix = query ? `?${query}` : ''
  return requestJson(`/api/projects/${encodeURIComponent(id)}/export${suffix}`, { method: 'POST' })
}
export const getMcpSnippet = (id) => requestJson(`/api/projects/${encodeURIComponent(id)}/mcp-snippet`)
export const getManifestIt = (id) => requestJson(`/api/projects/${encodeURIComponent(id)}/manifest`)
export const troubleshoot = (id, q) => requestJson(`/api/projects/${encodeURIComponent(id)}/troubleshoot?q=${encodeURIComponent(q)}`)

export const fetchMetadataValues = (projectId, field) =>
  requestJson(
    `/api/projects/${encodeURIComponent(projectId)}/metadata-values?field=${encodeURIComponent(field)}`,
  )

export const uploadIngestFiles = async (files, projectId = '') => {
  const form = new FormData()
  files.forEach((f) => form.append('files', f))
  const params = new URLSearchParams()
  if (projectId) params.set('project_id', projectId)
  const suffix = params.toString() ? `?${params}` : ''
  return requestForm(`/api/ingest/upload${suffix}`, form)
}

export const startIngest = (clean_first = false, formats = null) => requestJson('/api/ingest/start', {
  method: 'POST',
  body: JSON.stringify({ clean_first, formats }),
})

export const startProjectIngest = (
  projectId,
  clean_first = false,
  formats = null,
  sweep_removed_sources = false,
) =>
  requestJson(`/api/projects/${encodeURIComponent(projectId)}/ingest/start`, {
    method: 'POST',
    body: JSON.stringify({ clean_first, formats, sweep_removed_sources }),
  })

export const cancelIngest = () =>
  requestJson('/api/ingest/cancel', { method: 'POST' })

export const cancelProjectIngest = (projectId) =>
  requestJson(`/api/projects/${encodeURIComponent(projectId)}/ingest/cancel`, {
    method: 'POST',
  })

export const getIngestJob = () => requestJson('/api/ingest/job')

export const getProjectIngestJob = (projectId) =>
  requestJson(`/api/projects/${encodeURIComponent(projectId)}/ingest/job`)

export const listIngestFiles = (projectId = '') => {
  const params = new URLSearchParams()
  if (projectId) params.set('project_id', projectId)
  const query = params.toString()
  const suffix = query ? `?${query}` : ''
  return requestJson(`/api/ingest/files${suffix}`)
}

export const deleteProjectIngestFile = (projectId, filename) => {
  const params = new URLSearchParams()
  if (projectId) {
    params.set('project_id', projectId)
  }
  const query = params.toString()
  const suffix = query ? `?${query}` : ''
  return requestJson(
    `/api/ingest/files/${encodeURIComponent(filename)}${suffix}`,
    { method: 'DELETE' },
  )
}

export const previewFile = async (projectId, file) => {
  const form = new FormData()
  form.append('file', file)
  return requestForm(`/api/projects/${encodeURIComponent(projectId)}/preview`, form)
}
