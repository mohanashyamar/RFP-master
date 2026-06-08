import { requestJson } from '../lib/api-client'

export const getBlockMetadata = () => requestJson('/api/builder/blocks')

export const listDesignTemplates = () => requestJson('/api/builder/templates')

export const applyDesignTemplate = (templateId) =>
  requestJson(`/api/builder/templates/${encodeURIComponent(templateId)}/apply`, { method: 'POST' })

const orgQuery = (orgId) => (orgId ? `org_id=${encodeURIComponent(orgId)}` : '')

const platformPathWithQuery = (path, orgId) => {
  const q = orgQuery(orgId)
  const suffix = q ? `?${q}` : ''
  return `${path}${suffix}`
}

export const getPlatformDesign = (orgId) =>
  requestJson(platformPathWithQuery('/api/builder/platform/design', orgId))

export const savePlatformDesign = (design, compile, orgId) => {
  const params = new URLSearchParams()
  if (compile) params.set('compile', 'true')
  if (orgId) params.set('org_id', orgId)
  const suffix = params.toString() ? `?${params.toString()}` : ''
  return requestJson(`/api/builder/platform/design${suffix}`, {
    method: 'PUT',
    body: JSON.stringify({ design }),
  })
}

export const resetPlatformDesign = (orgId) =>
  requestJson(platformPathWithQuery('/api/builder/platform/design/reset', orgId), { method: 'POST' })

export const compilePlatformDesign = (orgId) =>
  requestJson(platformPathWithQuery('/api/builder/platform/design/compile', orgId), { method: 'POST' })

export const getLibraryDesign = (projectId) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/design`)

export const saveLibraryDesign = (projectId, design, compile = true) => {
  const base = `/api/builder/libraries/${encodeURIComponent(projectId)}/design`
  const path = compile ? `${base}?compile=true` : base
  return requestJson(path, { method: 'PUT', body: JSON.stringify({ design }) })
}

export const resetLibraryDesign = (projectId) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/design/reset`, {
    method: 'POST',
  })

export const applyLibrary = (projectId) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/apply`, { method: 'POST' })

export const compileLibraryDesign = (projectId) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/design/compile`, { method: 'POST' })

export const assignPromptTemplate = (projectId, templateId) =>
  requestJson(
    `/api/builder/libraries/${encodeURIComponent(projectId)}/prompt-templates/${encodeURIComponent(templateId)}/assign`,
    { method: 'POST' },
  )

export const listBuilderModels = (role, credentialId = null, source = 'offline') => {
  const params = new URLSearchParams({ source })
  if (role) params.set('role', role)
  if (credentialId) params.set('credential_id', credentialId)
  return requestJson(`/api/builder/models?${params}`)
}

export const listCredentials = () => requestJson('/api/builder/credentials')

export const saveCredential = (body) =>
  requestJson('/api/builder/credentials', { method: 'POST', body: JSON.stringify(body) })

export const testCredential = (credentialId) =>
  requestJson(`/api/builder/credentials/${encodeURIComponent(credentialId)}/test`, { method: 'POST' })

export const deleteCredential = (credentialId) =>
  requestJson(`/api/builder/credentials/${encodeURIComponent(credentialId)}`, { method: 'DELETE' })

export const getLibraryPrompts = (projectId) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/prompts`)

export const saveLibraryPrompts = (projectId, prompts) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/prompts`, {
    method: 'PUT',
    body: JSON.stringify(prompts),
  })

export const generatePreview = (projectId, question, maxResults = 5) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/generate-preview`, {
    method: 'POST',
    body: JSON.stringify({ question, max_results: maxResults }),
  })
