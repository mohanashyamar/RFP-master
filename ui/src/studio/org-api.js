import { requestJson } from '../lib/api-client'
import {
  buildCursorMcpConfigClient,
  buildOrgConnectionDetailsClient,
  isConnectionDetailsNotFound,
} from '../lib/org-connection-details'
import { getMcpSnippet } from './api'
import { consumeGenerateStream } from './stream-generate'

export const listOrganizations = () => requestJson('/api/organizations')

export const getCursorMcpConfig = () => requestJson('/api/mcp/cursor-config')

export const getOrgConnectionDetails = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/connection-details`)

const apiOrigin = () =>
  globalThis.window === undefined ? '' : globalThis.window.location.origin

/** Load connection details; falls back to client-built payload if API route is missing. */
export const loadCursorMcpConfig = async (organizations = []) => {
  try {
    return await getCursorMcpConfig()
  } catch (error) {
    if (!isConnectionDetailsNotFound(error) && error?.status !== 404) throw error
    return buildCursorMcpConfigClient(organizations)
  }
}

export const loadOrgConnectionDetails = async (
  orgId,
  { displayName, nodes = [], organizations = [] } = {},
) => {
  try {
    return await getOrgConnectionDetails(orgId)
  } catch (error) {
    if (!isConnectionDetailsNotFound(error)) throw error
    const fallback = buildOrgConnectionDetailsClient({
      orgId,
      displayName,
      nodes,
      organizations,
      apiOrigin: apiOrigin(),
    })
    const firstProject = fallback.project_ids[0]
    if (!firstProject) return fallback
    try {
      const mcp = await getMcpSnippet(firstProject)
      if (!mcp?.text) return fallback
      fallback.mcp_snippet_text = mcp.text
      try {
        fallback.mcp_snippet = JSON.parse(mcp.text)
      } catch {
        /* keep template */
      }
    } catch {
      /* MCP snippet optional */
    }
    return fallback
  }
}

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
