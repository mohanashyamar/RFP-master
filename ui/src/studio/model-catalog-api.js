import { getActiveOrgId } from '../lib/active-org-id'
import { requestJson } from '../lib/api-client'

const adminPath = (suffix = '') => `/api/admin/models${suffix}`

export const searchHubModels = (query, { task, modelClass, limit = 20 } = {}) => {
  const params = new URLSearchParams({ q: query })
  if (task) params.set('task', task)
  if (modelClass) params.set('class', modelClass)
  if (limit) params.set('limit', String(limit))
  return requestJson(`${adminPath('/hub/search')}?${params}`)
}

export const listAdminModels = ({ status, modelClass } = {}) => {
  const params = new URLSearchParams()
  if (status) params.set('status', status)
  if (modelClass) params.set('class', modelClass)
  const qs = params.toString()
  return requestJson(adminPath(qs ? `?${qs}` : ''))
}

export const provisionModel = (body) =>
  requestJson(adminPath('/provision'), { method: 'POST', body: JSON.stringify(body) })

export const triggerModelDownload = (modelId) =>
  requestJson(adminPath(`/${encodeURIComponent(modelId)}/download`), { method: 'POST' })

export const getModelProgress = (modelId) =>
  requestJson(adminPath(`/${encodeURIComponent(modelId)}/progress`))

export const activateModel = (modelId) =>
  requestJson(adminPath(`/${encodeURIComponent(modelId)}/activate`), { method: 'PATCH' })

export const deactivateModel = (modelId) =>
  requestJson(adminPath(`/${encodeURIComponent(modelId)}/deactivate`), { method: 'PATCH' })

export const deleteModel = (modelId, deleteFiles = false) => {
  const params = deleteFiles ? '?delete_files=true' : ''
  return requestJson(adminPath(`/${encodeURIComponent(modelId)}${params}`), { method: 'DELETE' })
}

export const listActiveModels = (modelClass, orgId = null) => {
  const params = modelClass ? `?class=${encodeURIComponent(modelClass)}` : ''
  const headers = orgId ? { 'X-Org-Id': orgId } : undefined
  return requestJson(`/api/models/active${params}`, { headers })
}

export const listOrgCloudModels = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/models/cloud`)

export const connectOrgCloudModel = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/models/connect`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const disconnectOrgCloudModel = (orgId, orgModelId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/models/${encodeURIComponent(orgModelId)}`, {
    method: 'DELETE',
  })

/** Live model list from an LLM provider endpoint (OpenAI, Anthropic, Ollama, etc.). */
export const fetchProviderModels = ({ baseUrl, apiKey = '' }) =>
  requestJson('/api/providers/models', {
    method: 'POST',
    body: JSON.stringify({ base_url: baseUrl, api_key: apiKey }),
  })

const ROLE_CLASS = {
  embedding: 'offline_embedding',
  rerank: 'offline_reranking',
  chat: 'online_llm',
}

/** Map catalog API row to builder/settings model option. */
export const mapCatalogRowToUiModel = (row, role) => {
  const requiresOrgCredential = Boolean(row.requires_org_credential)
  const orgConnected = requiresOrgCredential ? Boolean(row.org_connected) : true
  return {
    id: row.repo_id,
    label: row.display_name,
    role: row.role || role,
    provider: row.provider_tag || row.cloud_inference_provider || '',
    tier: row.tier || '',
    status: 'active',
    installed: true,
    requires_org_credential: requiresOrgCredential,
    org_connected: orgConnected,
    needs_connection: requiresOrgCredential && !orgConnected,
    requires_credential: requiresOrgCredential,
    cloud_byok: requiresOrgCredential,
  }
}

export const formatModelDropdownLabel = (model) => {
  const base = model?.label || model?.id || ''
  if (model?.needs_connection) return `${base} (connect API key)`
  if (model?.requires_org_credential && model?.org_connected) return `${base} (connected)`
  return base
}

export const isModelReadyForUse = (model) => !model?.needs_connection

/** Active catalog models for builder UI; falls back to legacy builder route when DB catalog is unavailable. */
export const listModelsForRole = async (role, { source = 'offline', credentialId = null, orgId = null } = {}) => {
  const modelClass = ROLE_CLASS[role]
  const resolvedOrgId = (orgId || getActiveOrgId() || '').trim() || null
  if (modelClass && source === 'offline') {
    try {
      const res = await listActiveModels(modelClass, resolvedOrgId)
      const rows = res.models || []
      if (rows.length) {
        return {
          models: rows.map((row) => mapCatalogRowToUiModel(row, role)),
          source: 'catalog',
        }
      }
    } catch {
      /* legacy builder route */
    }
  }
  const { listBuilderModels } = await import('./builder-api')
  return listBuilderModels(role, source, credentialId)
}
