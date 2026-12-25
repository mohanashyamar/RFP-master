import { requestJson } from '../lib/api-client'
import { ApiHttpError } from '../lib/api-http-error'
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

const connectionDetailsUnavailable = (reason, message) => ({
  unavailable: true,
  reason,
  message,
  _client_fallback: true,
})

/** Load connection details; falls back to client-built payload if API route is missing. */
export const loadCursorMcpConfig = async (organizations = []) => {
  try {
    return await getCursorMcpConfig()
  } catch (error) {
    if (!isConnectionDetailsNotFound(error)) throw error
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
    if (error instanceof ApiHttpError && error.isForbidden) {
      return connectionDetailsUnavailable(
        'permission_denied',
        'You do not have permission to view connection details for this organization.',
      )
    }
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

export const startOrganization = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/start`, { method: 'POST' })

export const stopOrganization = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/stop`, { method: 'POST' })

export const syncOrgProjects = (orgId) =>
  requestJson(`/api/workspace/structure/sync?org_id=${encodeURIComponent(orgId)}`, { method: 'POST' })

export const retagOrganization = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/retag`, { method: 'POST' })

export const listOrgMembers = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/members`)

export const replaceOrgMembers = (orgId, members) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/members`, {
    method: 'PUT',
    body: JSON.stringify({ members }),
  })

export const inviteOrgMember = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/members/invite`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const listOrgInvitations = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/invitations`)

export const createOrgInvitation = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/invitations`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const revokeOrgInvitation = (orgId, invitationId) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/invitations/${encodeURIComponent(invitationId)}/revoke`,
    { method: 'POST' },
  )

export const resendOrgInvitation = (orgId, invitationId) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/invitations/${encodeURIComponent(invitationId)}/resend`,
    { method: 'POST' },
  )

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
