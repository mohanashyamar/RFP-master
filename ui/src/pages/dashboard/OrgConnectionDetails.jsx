import { useMemo, useState } from 'react'
import PropTypes from 'prop-types'
import { useQuery } from '@tanstack/react-query'
import { CopyButton } from '../../components/CopyButton'
import { EmbedWidgetSnippetPanel } from '../../components/org/EmbedWidgetSnippetPanel'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { showDevInference } from '../../lib/product-mode'
import { loadOrgConnectionDetails } from '../../studio/org-api'

const DetailRow = ({ label, value, mono = true }) => {
  const text = value == null ? '' : String(value)
  if (!text) return null
  return (
    <div className="flex flex-wrap items-start gap-2 py-1.5 border-b border-slate-100 last:border-0">
      <span className="text-xs font-medium text-slate-500 w-28 shrink-0">{label}</span>
      <code
        className={`flex-1 text-xs text-slate-800 break-all ${mono ? 'font-mono' : ''}`}
      >
        {text}
      </code>
      <CopyButton text={text} label="Copy" />
    </div>
  )
}

DetailRow.propTypes = {
  label: PropTypes.string.isRequired,
  value: PropTypes.oneOfType([PropTypes.string, PropTypes.number]),
  mono: PropTypes.bool,
}

export const OrgConnectionDetails = ({
  orgId,
  orgDisplayName,
  organizations = [],
  defaultOpen = false,
}) => {
  const [open, setOpen] = useState(defaultOpen)
  const toggleOpen = () => setOpen((v) => !v)

  const { data: structureData } = useWorkspaceStructure(orgId)
  const structureNodes = structureData?.structure?.nodes || []

  const { data, isLoading, isError, error } = useQuery({
    queryKey: ['organizations', orgId, 'connection-details', structureNodes.length],
    queryFn: () =>
      loadOrgConnectionDetails(orgId, {
        displayName: orgDisplayName,
        nodes: structureNodes,
        organizations,
      }),
    enabled: Boolean(orgId) && open,
  })

  const apiOrigin =
    globalThis.window === undefined ? '' : globalThis.window.location.origin
  const usedFallback = Boolean(data?._client_fallback)
  const fullUrls = useMemo(() => {
    if (!data?.api) return {}
    const out = {}
    for (const [key, path] of Object.entries(data.api)) {
      out[key] = path.startsWith('http') ? path : `${apiOrigin}${path}`
    }
    return out
  }, [data, apiOrigin])

  const curlForUi = useMemo(() => {
    if (!data?.api?.search) return data?.curl_example || ''
    const body = data.org_root_scope_node_id
      ? `{"query":"your question","max_results":5,"scope_node_id":"${data.org_root_scope_node_id}"}`
      : '{"query":"your question","max_results":5}'
    const url = fullUrls.search || `${apiOrigin}${data.api.search}`
    return [
      `curl -X POST "${url}" \\`,
      '  -H "Content-Type: application/json" \\',
      `  -d '${body}'`,
    ].join('\n')
  }, [data, apiOrigin, fullUrls.search])

  const copyAllText = useMemo(() => {
    if (!data) return ''
    const lines = [
      `Organization: ${data.display_name || orgDisplayName} (${data.org_id})`,
      `Org ID: ${data.org_id}`,
      `Search collection: ${data.chroma_collection}`,
      ...(showDevInference ? [`Vector DB: ${data.vector_db_path}`] : []),
      `Libraries: ${(data.project_ids || []).join(', ') || '(none)'}`,
      '',
      'API (search):',
      fullUrls.search || data.api?.search,
      'API (generate):',
      fullUrls.generate || data.api?.generate,
      '',
      'MCP URL:',
      data.mcp_url || '',
      'MCP server name (Cursor):',
      data.mcp_server_key || '',
      'MCP server name (Claude Desktop):',
      data.mcp_claude_server_key || '',
      'MCP tool example:',
      data.mcp_tool_example || '',
      '',
      'MCP config — Cursor (JSON):',
      data.mcp_cursor_snippet_text || data.mcp_snippet_text || '',
      '',
      'MCP config — Claude Desktop (JSON):',
      data.mcp_claude_snippet_text || '',
      '',
      'Example curl:',
      curlForUi,
    ]
    return lines.join('\n')
  }, [data, orgDisplayName, fullUrls, curlForUi])

  if (!orgId) return null

  return (
    <div className="border border-slate-200 rounded-lg overflow-hidden bg-slate-50/50">
      <button
        type="button"
        onClick={toggleOpen}
        className="w-full flex items-center justify-between px-3 py-2 text-xs font-semibold text-slate-700 uppercase tracking-wide hover:bg-slate-100"
        aria-expanded={open}
      >
        <span>Connection details</span>
        <span className="text-slate-500 font-normal normal-case" aria-hidden="true">
          {open ? ' ▾' : ' ▸'}
        </span>
      </button>
      {open && (
        <div className="px-3 pb-3 space-y-2 border-t border-slate-200 bg-white">
          <p className="text-xs text-slate-500 pt-2">
            Copy API and MCP settings for <span className="font-medium">{orgDisplayName || orgId}</span>.
            Start the org before querying. Add <code className="text-[10px]">X-API-Key</code> if configured.
          </p>
          {isLoading && <p className="text-xs text-slate-500">Loading connection details…</p>}
          {data?.personal_mcp_key_note && (
            <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
              {data.personal_mcp_key_note}
            </p>
          )}
          {data?.personal_mcp_key_secret && (
            <div className="text-xs bg-slate-900 text-slate-100 rounded-lg px-3 py-2 font-mono break-all">
              {data.personal_mcp_key_secret}
            </div>
          )}
          {isError && (
            <p className="text-xs text-red-700" role="alert">
              {error?.message || 'Could not load connection details.'}
            </p>
          )}
          {data?.unavailable && (
            <output className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2 py-1 block">
              {data.message || 'Connection details are not available.'}
            </output>
          )}
          {usedFallback && !data?.unavailable && (
            <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2 py-1">
              Built from workspace data (API route not found). Restart the API to load full MCP paths from the server.
            </p>
          )}
          {data && !data.unavailable && (
            <>
              <div className="flex justify-end">
                <CopyButton text={copyAllText} label="Copy all" className="bg-indigo-50 border-indigo-200 text-indigo-800" />
              </div>
              <DetailRow label="Org ID" value={data.org_id} />
              <DetailRow label="Search collection" value={data.chroma_collection} />
              {showDevInference && (
                <DetailRow label="Vector DB" value={data.vector_db_path} />
              )}
              <DetailRow label="Libraries" value={(data.project_ids || []).join(', ') || '—'} />
              {data.org_root_scope_node_id && (
                <DetailRow label="Scope (root)" value={data.org_root_scope_node_id} />
              )}
              {(data.collections || []).map((coll) => (
                <DetailRow
                  key={coll.scope_node_id}
                  label={coll.display_name || coll.project_id}
                  value={`${coll.project_id} · node ${coll.scope_node_id}`}
                />
              ))}
              <p className="text-[10px] font-semibold text-slate-500 uppercase pt-2">REST API</p>
              <DetailRow label="Search URL" value={fullUrls.search} />
              <DetailRow label="Generate URL" value={fullUrls.generate} />
              <DetailRow label="curl example" value={curlForUi} />
              <EmbedWidgetSnippetPanel
                orgId={data.org_id}
                projectIds={data.project_ids || []}
                apiOrigin={apiOrigin}
              />
              <p className="text-[10px] font-semibold text-slate-500 uppercase pt-2">MCP (streamable HTTP)</p>
              <DetailRow label="MCP URL" value={data.mcp_url} />
              <DetailRow label="Tool example" value={data.mcp_tool_example} mono />
              <div className="space-y-1 pt-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-slate-500">Cursor — {data.mcp_server_key}</span>
                  <CopyButton
                    text={data.mcp_cursor_snippet_text || data.mcp_snippet_text}
                    label="Copy Cursor JSON"
                  />
                </div>
                <pre className="text-[10px] bg-slate-900 text-slate-100 p-2 rounded-lg overflow-x-auto max-h-40">
                  {data.mcp_cursor_snippet_text || data.mcp_snippet_text}
                </pre>
              </div>
              <div className="space-y-1 pt-1">
                <div className="flex items-center justify-between gap-2">
                  <span className="text-xs font-medium text-slate-500">
                    Claude Desktop — {data.mcp_claude_server_key || `smartd-${data.org_id}`}
                  </span>
                  <CopyButton text={data.mcp_claude_snippet_text} label="Copy Claude JSON" />
                </div>
                <p className="text-[10px] text-slate-500">
                  Uses npx mcp-remote (stdio). Merge into claude_desktop_config.json; restart Claude Desktop.
                </p>
                <pre className="text-[10px] bg-slate-900 text-slate-100 p-2 rounded-lg overflow-x-auto max-h-48">
                  {data.mcp_claude_snippet_text}
                </pre>
              </div>
            </>
          )}
        </div>
      )}
    </div>
  )
}

OrgConnectionDetails.propTypes = {
  orgId: PropTypes.string,
  orgDisplayName: PropTypes.string,
  organizations: PropTypes.arrayOf(PropTypes.object),
  defaultOpen: PropTypes.bool,
}
