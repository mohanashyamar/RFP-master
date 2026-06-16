import { requestJson, requestJsonWithMeta } from '../lib/api-client'

const designSaveHeaders = (expectedVersion, force = false) => {
  const headers = {}
  if (expectedVersion != null) {
    headers['If-Match'] = `W/"${expectedVersion}"`
  }
  return headers
}

const withForceQuery = (params, force) => {
  if (force) params.set('force', 'true')
  return params
}

export const getPipelineFieldSchema = () => requestJson('/api/builder/pipeline/field-schema')

export const getBlockTypeSchema = (blockType) =>
  requestJson(`/api/builder/blocks/${encodeURIComponent(blockType)}/schema`)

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

export const getPlatformDesign = async (orgId) => {
  const { data, designVersion } = await requestJsonWithMeta(
    platformPathWithQuery('/api/builder/platform/design', orgId),
  )
  return { ...data, designVersion: designVersion ?? data?.design_version ?? data?.design?.design_version }
}

export const savePlatformDesign = async (design, compile, orgId, options = {}) => {
  const params = withForceQuery(new URLSearchParams(), options.force)
  if (compile) params.set('compile', 'true')
  if (orgId) params.set('org_id', orgId)
  const suffix = params.toString() ? `?${params.toString()}` : ''
  const { data, designVersion } = await requestJsonWithMeta(`/api/builder/platform/design${suffix}`, {
    method: 'PUT',
    headers: designSaveHeaders(options.expectedVersion, options.force),
    body: JSON.stringify({ design }),
  })
  return { ...data, designVersion: designVersion ?? data?.design_version }
}

export const resetPlatformDesign = (orgId) =>
  requestJson(platformPathWithQuery('/api/builder/platform/design/reset', orgId), { method: 'POST' })

export const compilePlatformDesign = (orgId) =>
  requestJson(platformPathWithQuery('/api/builder/platform/design/compile', orgId), { method: 'POST' })

export const getLibraryDesign = async (projectId) => {
  const { data, designVersion } = await requestJsonWithMeta(
    `/api/builder/libraries/${encodeURIComponent(projectId)}/design`,
  )
  return {
    ...data,
    designVersion: designVersion ?? data?.design_version ?? data?.design?.design_version,
  }
}

export const saveLibraryDesign = async (projectId, design, compile = true, options = {}) => {
  const base = `/api/builder/libraries/${encodeURIComponent(projectId)}/design`
  const params = withForceQuery(new URLSearchParams(), options.force)
  if (compile) params.set('compile', 'true')
  const suffix = params.toString() ? `?${params.toString()}` : ''
  const { data, designVersion } = await requestJsonWithMeta(`${base}${suffix}`, {
    method: 'PUT',
    headers: designSaveHeaders(options.expectedVersion, options.force),
    body: JSON.stringify({ design }),
  })
  return { ...data, designVersion: designVersion ?? data?.design_version }
}

export const resetLibraryDesign = (projectId) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/design/reset`, {
    method: 'POST',
  })

export const applyLibrary = (projectId) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/apply`, { method: 'POST' })

export const compileLibraryDesign = (projectId) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/design/compile`, { method: 'POST' })

export const listLibraryDesignSnapshots = (projectId) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/design/history`)

export const createLibraryDesignSnapshot = (projectId, name) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/design/snapshot`, {
    method: 'POST',
    body: JSON.stringify({ name }),
  })

export const getLibraryDesignSnapshot = (projectId, snapshotId) =>
  requestJson(
    `/api/builder/libraries/${encodeURIComponent(projectId)}/design/history/${encodeURIComponent(snapshotId)}`,
  )

export const assignPromptTemplate = (projectId, templateId) =>
  requestJson(
    `/api/builder/libraries/${encodeURIComponent(projectId)}/prompt-templates/${encodeURIComponent(templateId)}/assign`,
    { method: 'POST' },
  )

export const assignBehaviorProfile = (projectId, profileId) =>
  requestJson(
    `/api/builder/libraries/${encodeURIComponent(projectId)}/behavior-profiles/${encodeURIComponent(profileId)}/assign`,
    { method: 'POST' },
  )

export const clearLibraryPromptOverrides = (projectId) =>
  requestJson(`/api/builder/libraries/${encodeURIComponent(projectId)}/prompts/clear-overrides`, {
    method: 'POST',
  })

export const listBuilderModels = (role, source = 'offline', credentialId = null) => {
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
