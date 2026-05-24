import { parseApiDetail } from './api-errors'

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

export const getBlockMetadata = () => request('/api/builder/blocks')

export const listDesignTemplates = () => request('/api/builder/templates')

export const applyDesignTemplate = (templateId) =>
  request(`/api/builder/templates/${encodeURIComponent(templateId)}/apply`, { method: 'POST' })

export const getPlatformDesign = () => request('/api/builder/platform/design')

export const savePlatformDesign = (design, compile = false) =>
  request(`/api/builder/platform/design${compile ? '?compile=true' : ''}`, {
    method: 'PUT',
    body: JSON.stringify({ design }),
  })

export const compilePlatformDesign = () =>
  request('/api/builder/platform/design/compile', { method: 'POST' })

export const getLibraryDesign = (projectId) =>
  request(`/api/builder/libraries/${encodeURIComponent(projectId)}/design`)

export const saveLibraryDesign = (projectId, design, compile = false) =>
  request(
    `/api/builder/libraries/${encodeURIComponent(projectId)}/design${compile ? '?compile=true' : ''}`,
    { method: 'PUT', body: JSON.stringify({ design }) },
  )

export const applyLibrary = (projectId) =>
  request(`/api/builder/libraries/${encodeURIComponent(projectId)}/apply`, { method: 'POST' })

export const compileLibraryDesign = (projectId) =>
  request(`/api/builder/libraries/${encodeURIComponent(projectId)}/design/compile`, { method: 'POST' })

export const assignPromptTemplate = (projectId, templateId) =>
  request(
    `/api/builder/libraries/${encodeURIComponent(projectId)}/prompt-templates/${encodeURIComponent(templateId)}/assign`,
    { method: 'POST' },
  )

export const listBuilderModels = (role, source = 'offline', credentialId = null) => {
  const params = new URLSearchParams({ source })
  if (role) params.set('role', role)
  if (credentialId) params.set('credential_id', credentialId)
  return request(`/api/builder/models?${params}`)
}

export const listCredentials = () => request('/api/builder/credentials')

export const saveCredential = (body) =>
  request('/api/builder/credentials', { method: 'POST', body: JSON.stringify(body) })

export const testCredential = (credentialId) =>
  request(`/api/builder/credentials/${encodeURIComponent(credentialId)}/test`, { method: 'POST' })

export const getLibraryPrompts = (projectId) =>
  request(`/api/builder/libraries/${encodeURIComponent(projectId)}/prompts`)

export const saveLibraryPrompts = (projectId, prompts) =>
  request(`/api/builder/libraries/${encodeURIComponent(projectId)}/prompts`, {
    method: 'PUT',
    body: JSON.stringify(prompts),
  })

export const generatePreview = (projectId, question, maxResults = 5) =>
  request(`/api/builder/libraries/${encodeURIComponent(projectId)}/generate-preview`, {
    method: 'POST',
    body: JSON.stringify({ question, max_results: maxResults }),
  })
