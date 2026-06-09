import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useTenantRoutes } from '../hooks/useTenantRoutes'
import { useQuery } from '@tanstack/react-query'
import { toast } from 'sonner'
import { useLibrary } from '../context/LibraryContext'
import { NAV } from '../studio/copy'
import { AnswerSources, resolveAnswerSources } from '../components/AnswerSources'
import { CopyButton } from '../components/CopyButton'
import { FeedbackButtons } from '../components/FeedbackButtons'
import { QueryHistoryList } from '../components/QueryHistoryList'
import { RetrievalStatusBanner } from '../components/RetrievalStatusBanner'
import { SearchPassageList } from '../components/SearchPassageList'
import { useQueryHistory } from '../hooks/useQueryHistory'
import { useOrg } from '../context/OrgContext'
import { useHealth, useWorkspaceStructure } from '../hooks/useApiQuery'
import { listProjects, searchProject, testSearch } from '../studio/api'
import { consumeGenerateStream } from '../studio/stream-generate'
import { normalizeSearchResult } from '../studio/normalize-result'
import { orgQuery, orgQueryStream } from '../studio/org-api'
import { StudioSearchFilters, emptySearchFilters } from './studio/StudioSearchFilters'
import {
  hasStaleMetadataInNodes,
  getStaleMetadataPresentation,
  isOrgStructureIncomplete,
  getUnplacedStructurePresentation,
} from '../lib/workspace-status'

const buildFilterPayload = (filters) => {
  const payload = {}
  Object.entries(filters).forEach(([key, value]) => {
    const text = String(value || '').trim()
    if (text) payload[key] = text
  })
  return payload
}

const applySearchResponse = (res, setters) => {
  const status = res.status || 'ok'
  setters.setSearchStatus(status)
  setters.setSearchMessage(res.message || '')
  setters.setBm25Stale(Boolean(res.metadata?.bm25_stale))
  setters.setPassages((res.results || []).map(normalizeSearchResult))
}

export default function QueryPage() {
  const routes = useTenantRoutes()
  const [searchParams, setSearchParams] = useSearchParams()
  const urlNodeId = searchParams.get('node') || ''
  const { activeOrgId } = useOrg()
  const { activeProjectId: contextProjectId, activeProjectDisplayName } = useLibrary()
  const { data: health } = useHealth()
  const { data: structureData } = useWorkspaceStructure(activeOrgId)
  const { data: projectsData } = useQuery({
    queryKey: ['projects-list', activeOrgId],
    queryFn: () => listProjects(activeOrgId),
  })
  const runningIds = new Set(projectsData?.running_project_ids || [])
  const structureNodes = structureData?.structure?.nodes || []
  const libraries = useMemo(
    () => structureNodes.filter((n) => n.project_id),
    [structureNodes],
  )
  const staleMetadataInOrg = useMemo(
    () => hasStaleMetadataInNodes(structureNodes),
    [structureNodes],
  )
  const staleMetadataCopy = getStaleMetadataPresentation()
  const orgStructureIncomplete = useMemo(
    () => isOrgStructureIncomplete(structureData),
    [structureData],
  )
  const unplacedCopy = getUnplacedStructurePresentation(structureData?.unplaced_count ?? 0)
  const [projectId, setProjectId] = useState('')
  const [scopeNodeId, setScopeNodeId] = useState('')
  const [useScope, setUseScope] = useState(false)
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [filters, setFilters] = useState(emptySearchFilters)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [passages, setPassages] = useState([])
  const [searchStatus, setSearchStatus] = useState(null)
  const [searchMessage, setSearchMessage] = useState('')
  const [bm25Stale, setBm25Stale] = useState(false)
  const [answer, setAnswer] = useState('')
  const [sources, setSources] = useState([])
  const [resultRows, setResultRows] = useState([])
  const [searching, setSearching] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')
  const historyKey = `product-query-${projectId || scopeNodeId || 'none'}`
  const { history, pushQuery, clearHistory } = useQueryHistory(historyKey)

  const kbReady = health?.db_ready !== false
  const activeProjectId = useScope ? '' : projectId
  const orgRootId = useMemo(() => {
    const nodes = structureData?.structure?.nodes || []
    return nodes.find((n) => n.type === 'organization')?.id || ''
  }, [structureData])

  useEffect(() => {
    if (contextProjectId && !projectId) {
      setProjectId(contextProjectId)
      setUseScope(false)
    }
  }, [contextProjectId, projectId])

  useEffect(() => {
    if (urlNodeId) {
      setScopeNodeId(urlNodeId)
      setUseScope(true)
      return
    }
    if (orgRootId) {
      setScopeNodeId(orgRootId)
    } else {
      setScopeNodeId('')
    }
  }, [activeOrgId, orgRootId, urlNodeId])

  const handleScopeNodeChange = (nodeId) => {
    setScopeNodeId(nodeId)
    const next = new URLSearchParams(searchParams)
    if (nodeId) next.set('node', nodeId)
    else next.delete('node')
    setSearchParams(next, { replace: true })
  }

  useEffect(() => {
    if (!projectId) return
    const valid = libraries.some((lib) => lib.project_id === projectId)
    if (!valid) {
      setProjectId('')
    }
  }, [activeOrgId, libraries, projectId])

  const scopeOptions = useMemo(() => {
    const nodes = structureData?.structure?.nodes || []
    return nodes.filter((n) => n.type !== 'collection' || !n.project_id)
  }, [structureData])

  const resetSearchFeedback = () => {
    setError('')
    setPassages([])
    setSearchStatus(null)
    setSearchMessage('')
    setBm25Stale(false)
  }

  const handleSearchOnly = async () => {
    if (!query.trim()) return
    if (useScope && orgStructureIncomplete) {
      toast.error(unplacedCopy.body)
      return
    }
    pushQuery(query.trim())
    setSearching(true)
    resetSearchFeedback()
    try {
      const filterPayload = buildFilterPayload(filters)
      const trimmed = query.trim()
      let res
      if (useScope) {
        res = await orgQuery(activeOrgId, {
          query: trimmed,
          scope_node_id: scopeNodeId,
          max_results: 8,
          generate: false,
          ...filterPayload,
        })
      } else if (runningIds.has(projectId)) {
        res = await searchProject(projectId, {
          query: trimmed,
          max_results: 8,
          ...filterPayload,
        })
      } else {
        res = await testSearch(projectId, trimmed, 8, filterPayload)
      }
      applySearchResponse(res, {
        setSearchStatus,
        setSearchMessage,
        setBm25Stale,
        setPassages,
      })
    } catch (e) {
      setError(e.message)
      toast.error(e.message)
    } finally {
      setSearching(false)
    }
  }

  const handleGenerate = async () => {
    if (!query.trim()) return
    if (!projectId && !useScope) return
    if (!scopeNodeId && useScope) return
    if (useScope && orgStructureIncomplete) {
      toast.error(unplacedCopy.body)
      return
    }
    pushQuery(query.trim())
    setGenerating(true)
    resetSearchFeedback()
    setAnswer('')
    setSources([])
    setResultRows([])
    try {
      const body = { question: query.trim(), max_results: 8, ...buildFilterPayload(filters) }
      const onDone = (payload) => {
        setAnswer(payload.answer ?? '')
        const rows = payload.results ?? []
        setResultRows(rows)
        setSources(resolveAnswerSources(payload.sources, rows))
        if (rows.length) {
          setPassages(rows.map(normalizeSearchResult))
        }
        setSearchStatus(payload.status ?? 'ok')
        setSearchMessage(payload.message ?? '')
        setBm25Stale(Boolean(payload.metadata?.bm25_stale))
      }
      const runner = useScope
        ? orgQueryStream(
            activeOrgId,
            { ...body, query: body.question, scope_node_id: scopeNodeId },
            {
              onToken: (token) => setAnswer((prev) => prev + token),
              onDone,
              onError: (msg) => {
                setError(msg)
                toast.error(msg)
              },
            },
          )
        : consumeGenerateStream(
            `/api/projects/${encodeURIComponent(projectId)}/generate/stream`,
            body,
            {
              onToken: (token) => setAnswer((prev) => prev + token),
              onDone,
              onError: (msg) => {
                setError(msg)
                toast.error(msg)
              },
            },
          )
      await runner
    } catch (e) {
      setError(e.message)
      toast.error(e.message)
    } finally {
      setGenerating(false)
    }
  }

  const showStatusBanner = (searchStatus && searchStatus !== 'ok') || bm25Stale

  return (
    <div className="space-y-5 max-w-3xl">
      <div>
        <h2 className="text-lg font-semibold text-slate-900">{NAV.search} your knowledge base</h2>
        <p className="text-sm text-slate-600 mt-1">
          Search passages or generate a grounded answer from indexed documents.
        </p>
        {contextProjectId && (
          <p className="text-xs text-slate-500 mt-2">
            Context:{' '}
            <span className="font-medium text-slate-700">
              {activeProjectDisplayName || contextProjectId}
            </span>
            {' '}
            <Link
              to={routes.libraryDocuments(contextProjectId)}
              className="text-indigo-600 hover:underline"
            >
              Change library
            </Link>
          </p>
        )}
      </div>
      {!kbReady && (
        <output className="block text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg p-3">
          Knowledge base is not ready. Index documents under Libraries before asking questions.
        </output>
      )}
      {kbReady && staleMetadataInOrg && (
        <output className={`block text-sm border rounded-lg p-3 ${staleMetadataCopy.className}`}>
          <p className="font-medium">{staleMetadataCopy.title}</p>
          <p className="mt-1 opacity-90">{staleMetadataCopy.body}</p>
        </output>
      )}
      {kbReady && useScope && orgStructureIncomplete && (
        <output className={`block text-sm border rounded-lg p-3 ${unplacedCopy.className}`}>
          <p className="font-medium">{unplacedCopy.title}</p>
          <p className="mt-1 opacity-90">{unplacedCopy.body}</p>
          <Link
            to={routes.organizationStructure}
            className="inline-block mt-2 text-sm font-medium text-amber-900 underline"
          >
            Open structure canvas
          </Link>
        </output>
      )}
      <div className="bg-white border border-slate-200 rounded-xl p-4 space-y-3">
        <label className="block text-sm font-medium text-slate-700">
          <span className="block">Library</span>
          <select
            value={useScope ? '' : projectId}
            disabled={useScope || !kbReady}
            onChange={(e) => setProjectId(e.target.value)}
            className="mt-1 block w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
          >
            <option value="">— Select library —</option>
            {libraries.map((lib) => (
              <option key={lib.project_id} value={lib.project_id}>
                {lib.display_name || lib.project_id}
              </option>
            ))}
          </select>
        </label>
        <button
          type="button"
          onClick={() => setAdvancedOpen((v) => !v)}
          className="text-xs font-medium text-slate-700"
          aria-expanded={advancedOpen}
        >
          Advanced scope & filters {advancedOpen ? '▾' : '▸'}
        </button>
        {advancedOpen && (
          <div className="space-y-3 pl-2 border-l-2 border-slate-100">
            <label className="flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={useScope}
                disabled={!kbReady}
                onChange={(e) => setUseScope(e.target.checked)}
              />
              <span>Search under a structure node (org / division / team)</span>
            </label>
            {useScope && (
              <select
                value={scopeNodeId}
                disabled={!kbReady}
                onChange={(e) => handleScopeNodeChange(e.target.value)}
                className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
                aria-label="Structure scope"
              >
                <option value="">— Select node —</option>
                {scopeOptions.map((n) => (
                  <option key={n.id} value={n.id}>
                    {n.display_name} ({n.type})
                  </option>
                ))}
              </select>
            )}
            <button
              type="button"
              onClick={() => setFiltersOpen((v) => !v)}
              className="text-xs font-medium text-slate-700"
              aria-expanded={filtersOpen}
            >
              Metadata filters {filtersOpen ? '▾' : '▸'}
            </button>
            {filtersOpen && (
              <StudioSearchFilters
                filters={filters}
                onChange={setFilters}
                projectId={activeProjectId}
              />
            )}
          </div>
        )}
        <QueryHistoryList history={history} onSelect={setQuery} onClear={clearHistory} />
        <textarea
          value={query}
          onChange={(e) => setQuery(e.target.value)}
          rows={3}
          disabled={!kbReady}
          placeholder="Ask a question…"
          className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm resize-none"
          aria-label="Question"
        />
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={
              !kbReady
              || searching
              || !query.trim()
              || (!useScope && !projectId)
              || (useScope && !scopeNodeId)
              || (useScope && orgStructureIncomplete)
            }
            onClick={handleSearchOnly}
            className="px-4 py-2 text-sm bg-slate-800 text-white rounded-lg disabled:opacity-40"
          >
            {searching ? 'Searching…' : 'Search passages'}
          </button>
          <button
            type="button"
            disabled={
              !kbReady
              || generating
              || !query.trim()
              || (!useScope && !projectId)
              || (useScope && !scopeNodeId)
              || (useScope && orgStructureIncomplete)
            }
            onClick={handleGenerate}
            className="px-4 py-2 text-sm bg-indigo-600 text-white rounded-lg disabled:opacity-40"
          >
            {generating ? 'Generating…' : 'Generate answer'}
          </button>
        </div>
      </div>
      {error && <p className="text-sm text-red-700 bg-red-50 p-3 rounded-lg">{error}</p>}
      {showStatusBanner && (
        <RetrievalStatusBanner
          status={searchStatus}
          message={searchMessage}
          bm25Stale={bm25Stale}
        />
      )}
      {(answer || generating) && (
        <div className="bg-indigo-50 border border-indigo-100 rounded-xl p-5 space-y-2">
          <div className="flex items-center justify-between gap-2">
            <p className="text-xs font-semibold text-indigo-700 uppercase tracking-wide">Answer</p>
            <CopyButton text={answer} label="Copy answer" />
          </div>
          <p className="text-sm text-slate-800 whitespace-pre-wrap leading-relaxed">
            {answer || (generating ? '…' : '')}
            {generating && <span className="inline-block w-2 h-4 bg-indigo-400 animate-pulse ml-0.5 align-middle" />}
          </p>
          <AnswerSources sources={sources} results={resultRows} tone="indigo" />
          <FeedbackButtons
            query={query}
            answer={answer}
            projectId={useScope ? undefined : projectId}
            orgId={activeOrgId}
            sources={sources}
            disabled={generating || !answer}
          />
        </div>
      )}
      {passages.length > 0 && (
        <details className="bg-white border border-slate-200 rounded-xl p-4" open>
          <summary className="text-sm font-medium text-slate-800 cursor-pointer">
            Passages ({passages.length}) — status {searchStatus || 'ok'}
          </summary>
          <SearchPassageList
            passages={passages}
            libraries={libraries}
            showLibrary={useScope}
          />
        </details>
      )}
    </div>
  )
}
