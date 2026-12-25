import { requestJson } from './api-client'

export const getOrgRateLimits = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/rate-limits`)

export const patchOrgRateLimits = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/rate-limits`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })

export const listOrgApiKeys = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/api-keys`)

export const createOrgApiKey = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/api-keys`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const revokeOrgApiKey = (orgId, keyId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/api-keys/${keyId}`, {
    method: 'DELETE',
  })

export const rotateOrgApiKey = (orgId, keyId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/api-keys/${keyId}/rotate`, {
    method: 'POST',
  })

export const getOrgIngestConfig = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/ingest-config`)

export const patchOrgIngestConfig = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/ingest-config`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })

export const getOrgWebhook = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/webhook`)

export const putOrgWebhook = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/webhook`, {
    method: 'PUT',
    body: JSON.stringify(body),
  })

export const deleteOrgWebhook = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/webhook`, {
    method: 'DELETE',
  })

export const testOrgWebhook = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/webhook/test`, {
    method: 'POST',
  })

export const getOrgSecurity = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/security`)

export const patchOrgSecurity = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/security`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })

export const listOrgConnectors = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/connectors`)

export const createOrgConnector = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/connectors`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const deleteOrgConnector = (orgId, connectorId) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/connectors/${encodeURIComponent(connectorId)}`,
    { method: 'DELETE' },
  )

export const testOrgConnector = (orgId, connectorId) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/connectors/${encodeURIComponent(connectorId)}/test`,
    { method: 'POST' },
  )

export const syncOrgConnector = (orgId, connectorId, body) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/connectors/${encodeURIComponent(connectorId)}/sync`,
    { method: 'POST', body: JSON.stringify(body || {}) },
  )

export const getOrgSso = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/sso`)

export const putOrgSso = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/sso`, {
    method: 'PUT',
    body: JSON.stringify(body),
  })

export const deleteOrgSso = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/sso`, { method: 'DELETE' })

export const testOrgSso = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/sso/test`, { method: 'POST' })

export const getSsoStatus = (orgId) =>
  requestJson(`/api/auth/sso/${encodeURIComponent(orgId)}/status`)

export const getOrgBm25 = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/bm25`)

export const getOrgTelemetry = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/telemetry`)

export const patchOrgTelemetry = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/telemetry`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })

export const deleteOrgTelemetry = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/telemetry`, {
    method: 'DELETE',
  })

export const getOrgRetrievalConfig = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/retrieval-config`)

export const patchOrgRetrievalConfig = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/retrieval-config`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })

export const deleteOrgRetrievalConfig = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/retrieval-config`, {
    method: 'DELETE',
  })

export const getOrgPromptConfig = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/prompt-config`)

export const patchOrgPromptConfig = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/prompt-config`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })

export const deleteOrgPromptConfig = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/prompt-config`, {
    method: 'DELETE',
  })

export const listOrgCollectionPrompts = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/collection-prompts`)

export const putOrgCollectionPrompt = (orgId, corpusType, body) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/collection-prompts/${encodeURIComponent(corpusType)}`,
    { method: 'PUT', body: JSON.stringify(body) },
  )

export const deleteOrgCollectionPrompt = (orgId, corpusType) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/collection-prompts/${encodeURIComponent(corpusType)}`,
    { method: 'DELETE' },
  )

export const listOrgBehaviorProfiles = () => requestJson('/api/prompt-templates')

export const getOrgBehaviorProfile = (profileId) =>
  requestJson(`/api/prompt-templates/${encodeURIComponent(profileId)}`)

export const saveOrgBehaviorProfile = (body) =>
  requestJson('/api/prompt-templates', { method: 'POST', body: JSON.stringify(body) })

export const deleteOrgBehaviorProfile = (profileId) =>
  requestJson(`/api/prompt-templates/${encodeURIComponent(profileId)}`, { method: 'DELETE' })

export const listOrgRoles = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/roles`)

export const createOrgRole = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/roles`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const patchOrgRole = (orgId, roleKey, body) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/roles/${encodeURIComponent(roleKey)}`,
    { method: 'PATCH', body: JSON.stringify(body) },
  )

export const deleteOrgRole = (orgId, roleKey) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/roles/${encodeURIComponent(roleKey)}`,
    { method: 'DELETE' },
  )

export const getOrgAccess = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/access`)

export const listOrgAuditEvents = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/audit-events?limit=50`)

export const getOrgAuditRetention = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/audit-retention`)

export const patchOrgAuditRetention = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/audit-retention`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })

export const purgeOrgAuditRetention = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/audit-retention/purge`, {
    method: 'POST',
  })

export const listMyMcpApiKeys = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/my-api-keys`)

export const createMyMcpApiKey = (orgId, body = {}) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/my-api-keys`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const revokeMyMcpApiKey = (orgId, keyId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/my-api-keys/${keyId}`, {
    method: 'DELETE',
  })

export const rotateMyMcpApiKey = (orgId, keyId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/my-api-keys/${keyId}/rotate`, {
    method: 'POST',
  })
