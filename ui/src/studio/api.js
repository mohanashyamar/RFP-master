import { requestForm, requestJson } from '../lib/api-client'
import { buildOrgRequestHeaders, normalizeFeedbackPayload } from './query-contract'

export { requestJson as request } from '../lib/api-client'

export const fetchCapabilities = () => requestJson('/api/environment/capabilities')
export const listProjects = (orgId) => {
  const options = {}
  const id = String(orgId || '').trim()
  if (id) {
    options.headers = buildOrgRequestHeaders(id)
  }
  const path = id ? `/api/projects?org_id=${encodeURIComponent(id)}` : '/api/projects'
  return requestJson(path, options)
}
export const getProject = (id, options) =>
  requestJson(`/api/projects/${encodeURIComponent(id)}`, options)
export const createProject = (body) => requestJson('/api/projects', { method: 'POST', body: JSON.stringify(body) })
export const updateProject = (id, body) => requestJson(`/api/projects/${encodeURIComponent(id)}`, { method: 'PATCH', body: JSON.stringify(body) })
export const setProjectModels = (id, body) => updateProject(id, body)
export const duplicateProject = (id, body) => requestJson(`/api/projects/${encodeURIComponent(id)}/duplicate`, { method: 'POST', body: JSON.stringify(body) })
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

export const submitFeedback = (body) =>
  requestJson('/api/feedback', {
    method: 'POST',
    body: JSON.stringify(
      normalizeFeedbackPayload({
        rating: body.rating,
        query: body.query,
        answer: body.answer,
        projectId: body.project_id,
        orgId: body.org_id,
        sources: body.sources,
        correction: body.correction,
        resultIds: body.result_ids,
      }),
    ),
  })

export const fetchMetadataValues = (projectId, field) =>
  requestJson(
    `/api/projects/${encodeURIComponent(projectId)}/metadata-values?field=${encodeURIComponent(field)}`,
  )

export const uploadIngestFiles = async (files, projectId) => {
  if (!projectId) {
    throw new Error('projectId is required for ingest upload')
  }
  const form = new FormData()
  files.forEach((f) => form.append('files', f))
  return requestForm(`/api/projects/${encodeURIComponent(projectId)}/ingest/upload`, form)
}

export const startProjectIngest = (
  projectId,
  clean_first = false,
  formats = null,
  sweep_removed_sources = true,
) =>
  requestJson(`/api/projects/${encodeURIComponent(projectId)}/ingest/start`, {
    method: 'POST',
    body: JSON.stringify({ clean_first, formats, sweep_removed_sources }),
  })

export const cancelProjectIngest = (projectId) =>
  requestJson(`/api/projects/${encodeURIComponent(projectId)}/ingest/cancel`, {
    method: 'POST',
  })

export const pauseProjectIngest = (projectId) =>
  requestJson(`/api/projects/${encodeURIComponent(projectId)}/ingest/pause`, {
    method: 'POST',
  })

export const resumeProjectIngest = (projectId, jobId) =>
  requestJson(
    `/api/projects/${encodeURIComponent(projectId)}/ingest/resume?job_id=${encodeURIComponent(jobId)}`,
    { method: 'POST' },
  )

export const getProjectIngestJob = (projectId) =>
  requestJson(`/api/projects/${encodeURIComponent(projectId)}/ingest/job`)

export const listIngestFiles = (projectId) => {
  if (!projectId) {
    return Promise.resolve({ files: [] })
  }
  return requestJson(`/api/projects/${encodeURIComponent(projectId)}/ingest/files`)
}

export const deleteProjectIngestFile = (projectId, filename) =>
  requestJson(
    `/api/projects/${encodeURIComponent(projectId)}/ingest/files/${encodeURIComponent(filename)}`,
    { method: 'DELETE' },
  )

export const previewFile = async (projectId, file) => {
  const form = new FormData()
  form.append('file', file)
  return requestForm(`/api/projects/${encodeURIComponent(projectId)}/preview`, form)
}
