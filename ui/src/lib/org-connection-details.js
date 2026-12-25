/** Builds org connection details client-side: MCP snippets, API paths, curl examples, and project IDs. */

import { ApiHttpError } from './api-http-error'
import { APP_NAME } from './product-brand'

const SMARTD_PREFIX = `${APP_NAME} — `

const orgCollectionName = (orgId) => `${String(orgId).replaceAll('-', '_')}_kb`

const orgVectorPath = (orgId) => `projects/_workspace/orgs/${orgId}/vector_db`

const browserOrigin = () => {
  const origin = globalThis.location?.origin
  if (typeof origin === 'string' && origin.length > 0) {
    return origin
  }
  return null
}

const trimTrailingSlash = (value = '') => {
  if (!value.endsWith('/')) {
    return value
  }
  return value.slice(0, -1)
}

const mcpBaseUrl = () => {
  const origin = browserOrigin()
  if (origin) {
    return origin
  }
  const port = import.meta.env.VITE_MCP_PORT || '8081'
  const host = import.meta.env.VITE_MCP_PUBLIC_HOST || 'localhost'
  return `http://${host}:${port}`
}

export const mcpServerDisplayKey = (displayName, orgId, organizations = []) => {
  const name = (displayName || orgId).trim() || orgId
  const base = `${SMARTD_PREFIX}${name}`
  const sameName = organizations.filter(
    (o) => ((o.display_name || o.id || '').trim() || o.id) === name,
  )
  if (sameName.length > 1) {
    return `${base} (${orgId})`
  }
  return base
}

const apiPaths = (orgId) => ({
  search: `/api/organizations/${orgId}/search`,
  generate: `/api/organizations/${orgId}/generate`,
  query: `/api/organizations/${orgId}/query`,
  runtime_status: `/api/organizations/${orgId}/runtime-status`,
  projects: `/api/organizations/${orgId}/projects`,
})

const claudeDesktopServerKey = (orgId) => `smartd-${orgId}`

const buildClaudeDesktopMcpSnippet = (orgId) => {
  const serverKey = claudeDesktopServerKey(orgId)
  const mcpUrl = `${mcpBaseUrl()}/mcp`
  return {
    org_id: orgId,
    mcp_server_key: serverKey,
    mcpServers: {
      [serverKey]: {
        command: 'npx',
        args: [
          '-y',
          'mcp-remote@0.1.17',
          mcpUrl,
          '--allow-http',
          '--header',
          `X-Org-Id:${orgId}`,
          '--header',
          'X-API-Key:${SMARTD_API_KEY}',
        ],
        env: {
          SMARTD_API_KEY: '',
        },
      },
    },
  }
}

const buildMcpSnippet = (orgId, displayName, organizations = []) => {
  const mcpUrl = `${mcpBaseUrl()}/mcp`
  const serverKey = mcpServerDisplayKey(displayName, orgId, organizations)
  return {
    org_id: orgId,
    mcp_server_key: serverKey,
    mcpServers: {
      [serverKey]: {
        url: mcpUrl,
        headers: {
          'X-API-Key': '<SMARTD_API_KEY>',
          'X-Org-Id': orgId,
        },
      },
    },
  }
}

export const buildCursorMcpConfigClient = (organizations = []) => {
  const servers = {}
  const usedKeys = {}
  for (const org of organizations) {
    const orgId = org.id
    const displayName = org.display_name || orgId
    let key = mcpServerDisplayKey(displayName, orgId, organizations)
    if (usedKeys[key] && usedKeys[key] !== orgId) {
      key = `${SMARTD_PREFIX}${displayName} (${orgId})`
    }
    usedKeys[key] = orgId
    servers[key] = {
      url: `${mcpBaseUrl()}/mcp`,
      headers: {
        'X-API-Key': '<SMARTD_API_KEY>',
        'X-Org-Id': orgId,
      },
    }
  }
  return { mcpServers: servers }
}

export const buildOrgConnectionDetailsClient = ({
  orgId,
  displayName,
  nodes = [],
  organizations = [],
  apiOrigin = '',
}) => {
  const orgNodes = nodes.filter((n) => n.org_id === orgId || (!n.org_id && n.type === 'organization'))
  const collections = orgNodes
    .filter((n) => n.project_id)
    .map((n) => ({
      project_id: n.project_id,
      scope_node_id: n.id,
      display_name: n.display_name,
    }))
  const projectIds = [...new Set(collections.map((c) => c.project_id))]
  const root = orgNodes.find((n) => n.type === 'organization' && (n.parent_id == null || n.parent_id === ''))
  const orgRootScopeNodeId = root?.id ?? null
  const api = apiPaths(orgId)
  const base = trimTrailingSlash(apiOrigin)
  const searchUrl = base ? `${base}${api.search}` : api.search
  const body = orgRootScopeNodeId
    ? `{"query":"your question","max_results":5,"scope_node_id":"${orgRootScopeNodeId}"}`
    : '{"query":"your question","max_results":5}'
  const curlExample = [
    `curl -X POST "${searchUrl}" \\`,
    '  -H "Content-Type: application/json" \\',
    `  -d '${body}'`,
  ].join('\n')
  const mcpUrl = `${mcpBaseUrl()}/mcp`
  const mcpSnippet = buildMcpSnippet(orgId, displayName, organizations)
  const mcpClaudeSnippet = buildClaudeDesktopMcpSnippet(orgId)
  const mcpToolExample = `search_org_knowledge(org_id="${orgId}", query="your question", max_results=15)`
  const mcpGenerateExample = `search_org_knowledge(org_id="${orgId}", query="alternate phrasing", max_results=15)`
  return {
    org_id: orgId,
    display_name: displayName || orgId,
    chroma_collection: orgCollectionName(orgId),
    vector_db_path: orgVectorPath(orgId),
    project_ids: projectIds,
    collections,
    org_root_scope_node_id: orgRootScopeNodeId,
    mcp_url: mcpUrl,
    mcp_server_key: mcpSnippet.mcp_server_key,
    mcp_claude_server_key: mcpClaudeSnippet.mcp_server_key,
    mcp_tool_example: mcpToolExample,
    mcp_generate_example: mcpGenerateExample,
    api,
    mcp_snippet: mcpSnippet,
    mcp_snippet_text: JSON.stringify(mcpSnippet, null, 2),
    mcp_cursor_snippet: mcpSnippet,
    mcp_cursor_snippet_text: JSON.stringify(mcpSnippet, null, 2),
    mcp_claude_snippet: mcpClaudeSnippet,
    mcp_claude_snippet_text: JSON.stringify(mcpClaudeSnippet, null, 2),
    curl_example: curlExample,
    _client_fallback: true,
  }
}

export const isConnectionDetailsNotFound = (error) => {
  if (error instanceof ApiHttpError) return error.isNotFound
  const status = error?.status ?? error?.response?.status
  return status === 404
}
