import { useCallback, useEffect, useState } from 'react'
import { COPY } from '../../studio/copy'
import { exportProject, getMcpSnippet, listIngestFiles, testSearch, troubleshoot } from '../../studio/api'
import { StudioSearchFilters, emptySearchFilters } from './StudioSearchFilters'

const hasActiveFilters = (filters) =>
  Object.values(filters).some((v) => String(v || '').trim())

const hasCorpusTags = (tags) =>
  tags && Object.values(tags).some((v) => String(v || '').trim())

export const StudioTryConnect = ({
  projectId,
  status,
  corpusTags,
  busy,
  setBusy,
  setError,
}) => {
  const [query, setQuery] = useState('')
  const [searchResults, setSearchResults] = useState(null)
  const [hints, setHints] = useState(null)
  const [mcpText, setMcpText] = useState('')
  const [exportPath, setExportPath] = useState('')
  const [showMcp, setShowMcp] = useState(false)
  const [filters, setFilters] = useState(emptySearchFilters)
  const [sourceOptions, setSourceOptions] = useState([])

  const loadSources = useCallback(async () => {
    try {
      const d = await listIngestFiles()
      const names = (d.files || []).map((f) => f.name).filter(Boolean)
      setSourceOptions([...new Set(names)].sort())
    } catch {
      setSourceOptions([])
    }
  }, [])

  useEffect(() => {
    loadSources()
  }, [loadSources, projectId])

  const buildFilterPayload = () => {
    const payload = {}
    Object.entries(filters).forEach(([key, value]) => {
      const text = String(value || '').trim()
      if (text) payload[key] = text
    })
    return payload
  }

  const handleTestSearch = async () => {
    if (!projectId || !query.trim()) return
    setBusy(true)
    setError('')
    setHints(null)
    try {
      const filterPayload = buildFilterPayload()
      const res = await testSearch(projectId, query.trim(), 5, filterPayload)
      setSearchResults(res)
      if (res.total_found === 0) {
        const t = await troubleshoot(projectId, query.trim())
        setHints(t.hints || [])
      }
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleMcp = async () => {
    if (!projectId) return
    setBusy(true)
    try {
      const res = await getMcpSnippet(projectId)
      setMcpText(res.text || '')
      setShowMcp(true)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleExport = async () => {
    if (!projectId) return
    setBusy(true)
    try {
      const res = await exportProject(projectId)
      setExportPath(res.path)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleCopyMcp = () => {
    if (mcpText) navigator.clipboard.writeText(mcpText)
  }

  const filtersActive = hasActiveFilters(filters)
  const tagsMissing = filtersActive && !hasCorpusTags(corpusTags)

  return (
    <section className="space-y-4">
      <h2 className="text-lg font-semibold text-slate-900">{COPY.step5Title}</h2>
      <p className="text-sm text-slate-600">{COPY.step5Hint}</p>
      {status === 'rebuild_required' && (
        <div className="bg-amber-50 border border-amber-200 rounded-lg p-3 text-sm text-amber-900">
          Settings changed — run <strong>Rebuild from scratch</strong> on the Files step, then test again.
        </div>
      )}
      <StudioSearchFilters
        filters={filters}
        onChange={setFilters}
        sourceOptions={sourceOptions}
      />
      {tagsMissing && (
        <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-3" role="status">
          {COPY.narrowSearchEmptyTags}
        </p>
      )}
      <div className="flex gap-2">
        <input
          type="text"
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          placeholder="Ask a test question…"
          className="flex-1 border border-slate-300 rounded-lg px-3 py-2 text-sm"
          aria-label="Test question"
          onKeyDown={(e) => e.key === 'Enter' && handleTestSearch()}
        />
        <button
          type="button"
          onClick={handleTestSearch}
          disabled={busy}
          className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-lg hover:bg-indigo-700 disabled:opacity-50"
        >
          {COPY.testSearch}
        </button>
      </div>
      {searchResults && (
        <p className="text-xs text-slate-500" role="status">
          Status: {searchResults.status || 'unknown'}
          {searchResults.total_found === 0 ? ' — no matches' : ` — ${searchResults.total_found} result(s)`}
        </p>
      )}
      {searchResults?.results?.length > 0 && (
        <ul className="space-y-2 text-sm text-slate-700 border border-slate-200 rounded-lg p-3 max-h-48 overflow-y-auto">
          {searchResults.results.map((r, i) => (
            <li key={i} className="border-b border-slate-100 pb-2 last:border-0">
              {r.document?.slice(0, 200)}
              {r.document?.length > 200 ? '…' : ''}
            </li>
          ))}
        </ul>
      )}
      {searchResults?.total_found === 0 && searchResults?.status === 'no_match' && !tagsMissing && (
        <p className="text-sm text-slate-600">No passages matched your question with the current filters.</p>
      )}
      {hints?.length > 0 && (
        <div className="border border-sky-200 bg-sky-50 rounded-lg p-3 space-y-2">
          <p className="text-sm font-medium text-sky-900">Why is search empty?</p>
          {hints.map((h, i) => (
            <p key={i} className="text-sm text-sky-800">
              <strong>{h.title}</strong> — {h.body}
            </p>
          ))}
        </div>
      )}
      <div className="flex flex-wrap gap-3">
        <button
          type="button"
          onClick={handleMcp}
          disabled={busy || !projectId}
          className="text-sm text-indigo-600 hover:underline disabled:opacity-50"
        >
          Copy MCP connection for assistant
        </button>
        <button
          type="button"
          onClick={handleExport}
          disabled={busy || !projectId}
          className="text-sm text-indigo-600 hover:underline disabled:opacity-50"
        >
          Export for IT (app scaffold)
        </button>
      </div>
      {showMcp && mcpText && (
        <div className="space-y-2">
          <pre className="text-xs bg-slate-900 text-slate-100 p-3 rounded-lg overflow-x-auto">{mcpText}</pre>
          <button type="button" onClick={handleCopyMcp} className="text-sm text-indigo-600 hover:underline">
            Copy to clipboard
          </button>
        </div>
      )}
      {exportPath && <p className="text-xs text-slate-500">Exported to: {exportPath}</p>}
    </section>
  )
}
