import { requestJson } from '../lib/api-client'
import { consumeGenerateStream } from './stream-generate'

export const listOrganizations = () => requestJson('/api/organizations')

export const createOrganization = (body) =>
  requestJson('/api/organizations', { method: 'POST', body: JSON.stringify(body) })

export const updateOrganizationApi = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })

export const deleteOrganizationApi = (orgId, { hardProjects = false } = {}) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}`, {
    method: 'DELETE',
    body: JSON.stringify({ confirm: true, hard_projects: hardProjects }),
  })

export const activateOrganization = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/activate`, { method: 'POST' })

export const startOrganization = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/start`, { method: 'POST' })

export const stopOrganization = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/stop`, { method: 'POST' })

export const syncOrgProjects = (orgId) =>
  requestJson(`/api/workspace/structure/sync?org_id=${encodeURIComponent(orgId)}`, { method: 'POST' })

export const migrateOrgLegacyIndex = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/migrate-legacy-index`, {
    method: 'POST',
  })

export const retagOrganization = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/retag`, { method: 'POST' })

/** Primary org query — search when generate is false. */
export const orgQuery = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/query`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const orgQueryStream = (orgId, body, handlers, options = {}) =>
  consumeGenerateStream(
    `/api/organizations/${encodeURIComponent(orgId)}/query/stream`,
    body,
    handlers,
    options,
  )
