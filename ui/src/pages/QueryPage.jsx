import { useEffect, useMemo, useState } from 'react'
import { Link, useSearchParams } from 'react-router-dom'
import { useTenantRoutes } from '../hooks/useTenantRoutes'
import { useQuery } from '@tanstack/react-query'
import { useLibrary } from '../context/LibraryContext'
import { PageHeader } from '../components/PageHeader'
import { AnswerSources } from '../components/AnswerSources'
import { CopyButton } from '../components/CopyButton'
import { FeedbackButtons } from '../components/FeedbackButtons'
import { QueryHistoryList } from '../components/QueryHistoryList'
import { RetrievalStatusBanner } from '../components/RetrievalStatusBanner'
import { SearchPassageList } from '../components/SearchPassageList'
import { CitationPreviewDrawer } from '../components/citations/CitationPreviewDrawer'
import { FaithfulnessBadge } from '../components/eval/FaithfulnessBadge'
import { AgenticTracePanel } from '../components/query/AgenticTracePanel'
import { useQueryHistory } from '../hooks/useQueryHistory'
import { useStreamAbort } from '../hooks/useStreamAbort'
import { useOrg } from '../context/OrgContext'
import { useAuth } from '../context/AuthContext'
import { markOnboardingStep } from '../lib/onboarding-progress'
import { useHealth, useWorkspaceStructure } from '../hooks/useApiQuery'
import { listIngestFiles, listProjects } from '../studio/api'
import { QueryPageAlerts } from './QueryPageAlerts'
import { isQueryActionDisabled } from './query-page-disabled'
import { runGenerate, runSearchOnly } from './query-page-actions'
import { useQueryPageScope } from './useQueryPageScope'
import { StudioSearchFilters, emptySearchFilters } from './studio/StudioSearchFilters'
import {
  hasStaleMetadataInNodes,
  getStaleMetadataPresentation,
  isOrgStructureIncomplete,
  getUnplacedStructurePresentation,
} from '../lib/workspace-status'

export default function QueryPage() {
  const routes = useTenantRoutes()
  const [searchParams, setSearchParams] = useSearchParams()
  const urlNodeId = searchParams.get('node') || ''
  const { activeOrgId } = useOrg()
  const { user } = useAuth()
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
  const {
    projectId,
    setProjectId,
    scopeNodeId,
    useScope,
    setUseScope,
    handleScopeNodeChange,
  } = useQueryPageScope({
    contextProjectId,
    urlNodeId,
    activeOrgId,
    structureData,
    libraries,
    searchParams,
    setSearchParams,
  })
  const [advancedOpen, setAdvancedOpen] = useState(false)
  const [query, setQuery] = useState('')
  const [maxResults, setMaxResults] = useState(8)
  const [filters, setFilters] = useState(emptySearchFilters)
  const [filtersOpen, setFiltersOpen] = useState(false)
  const [passages, setPassages] = useState([])
  const [searchStatus, setSearchStatus] = useState(null)
  const [searchMessage, setSearchMessage] = useState('')
  const [bm25Stale, setBm25Stale] = useState(false)
  const [answer, setAnswer] = useState('')
  const [sources, setSources] = useState([])
  const [resultRows, setResultRows] = useState([])
  const [faithfulness, setFaithfulness] = useState(null)
  const [agenticMode, setAgenticMode] = useState(false)
  const [agenticTrace, setAgenticTrace] = useState(null)
  const [searching, setSearching] = useState(false)
  const [generating, setGenerating] = useState(false)
  const [error, setError] = useState('')
  const [openCitation, setOpenCitation] = useState('')
  const [activeCitation, setActiveCitation] = useState(null)
  const [sourceOptions, setSourceOptions] = useState([])
  const historyKey = `product-query-${projectId || scopeNodeId || 'none'}`
  const { history, pushQuery, clearHistory } = useQueryHistory(historyKey)
  const { beginStream, endStream, abortStream } = useStreamAbort()

  useEffect(() => {
    const preset = (searchParams.get('q') || '').trim()
    if (preset) setQuery(preset)
  }, [searchParams])

  const openCitedSource = (source) => {
    markOnboardingStep(user?.user_id, 'citation')
    setOpenCitation(source)
    const match = passages.findIndex((row) => row.source === source)
    const matchedRow = match >= 0 ? passages[match] : resultRows.find((row) => row.source === source)
    setActiveCitation(matchedRow || { source, page: 1, bboxes: [] })
    const target = document.getElementById(`citation-${match >= 0 ? match : 0}`)
    target?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  }

  const kbReady = health?.db_ready !== false
  const activeProjectId = useScope ? '' : projectId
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
    setAnswer('')
    setSources([])
    setResultRows([])
    setFaithfulness(null)
    setAgenticTrace(null)
  }

  useEffect(() => {
    if (!activeProjectId) {
      setSourceOptions([])
      return undefined
    }
    let cancelled = false
    listIngestFiles(activeProjectId)
      .then((data) => {
        if (cancelled) return
        const names = (data.files || []).map((file) => file.name).filter(Boolean)
        setSourceOptions([...new Set(names)].sort((a, b) => a.localeCompare(b)))
      })
      .catch(() => {
        if (!cancelled) setSourceOptions([])
      })
    return () => {
      cancelled = true
    }
  }, [activeProjectId])

  const searchSetters = {
    setSearchStatus,
    setSearchMessage,
    setBm25Stale,
    setPassages,
  }

  const handleSearchOnly = () => {
    markOnboardingStep(user?.user_id, 'ask')
    return runSearchOnly({
      query,
      useScope,
      orgStructureIncomplete,
      unplacedCopy,
      pushQuery,
      filters,
      activeOrgId,
      scopeNodeId,
      runningIds,
      projectId,
      maxResults,
      setSearching,
      resetSearchFeedback,
      setError,
      setters: searchSetters,
    })
  }

  const handleGenerate = async () => {
    const signal = beginStream()
    try {
      markOnboardingStep(user?.user_id, 'ask')
      await runGenerate({
        query,
        projectId,
        useScope,
        scopeNodeId,
        orgStructureIncomplete,
        unplacedCopy,
        pushQuery,
        filters,
        activeOrgId,
        signal,
        maxResults,
        agentic: agenticMode,
        setGenerating,
        resetSearchFeedback,
        setAnswer,
        setSources,
        setResultRows,
        setFaithfulness,
        setAgenticTrace,
        setError,
        setters: searchSetters,
      })
    } finally {
      endStream()
    }
  }

  const showStatusBanner = (searchStatus && searchStatus !== 'ok') || bm25Stale
  const actionDisabledBase = {
    kbReady,
    query,
    useScope,
    projectId,
    scopeNodeId,
    orgStructureIncomplete,
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Ask"
        description="Search passages or generate a grounded answer from indexed documents."
      />
      <div>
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
      <QueryPageAlerts
        kbReady={kbReady}
        staleMetadataInOrg={staleMetadataInOrg}
        staleMetadataCopy={staleMetadataCopy}
        useScope={useScope}
        orgStructureIncomplete={orgStructureIncomplete}
        unplacedCopy={unplacedCopy}
        routes={routes}
      />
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
                sourceOptions={sourceOptions}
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
          maxLength={4000}
          className="w-full border border-slate-200 rounded-lg px-3 py-2 text-sm resize-y min-h-[5.5rem]"
          aria-label="Question"
        />
        <div className="flex flex-wrap items-end gap-3">
          <label className="text-xs text-slate-600">
            <span className="block mb-1">Results</span>
            <select
              value={maxResults}
              onChange={(e) => setMaxResults(Number(e.target.value))}
              className="border border-slate-300 rounded-lg px-2 py-2 text-sm bg-white"
              aria-label="Maximum results"
            >
              {[5, 8, 10, 15, 20].map((n) => (
                <option key={n} value={n}>{n}</option>
              ))}
            </select>
          </label>
          <button
            type="button"
            disabled={isQueryActionDisabled({ ...actionDisabledBase, busy: searching })}
            onClick={handleSearchOnly}
            className="px-4 py-2 text-sm bg-slate-800 text-white rounded-lg disabled:opacity-40"
          >
            {searching ? 'Searching…' : 'Search passages'}
          </button>
          <label className="inline-flex items-center gap-2 rounded-lg border border-slate-200 bg-slate-50 px-3 py-2 text-xs font-medium text-slate-700 cursor-pointer select-none">
            <input
              type="checkbox"
              checked={agenticMode}
              disabled={!kbReady || generating}
              onChange={(e) => setAgenticMode(e.target.checked)}
              className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
              aria-label="Agentic Multi-Hop"
            />
            <span>Agentic Multi-Hop</span>
          </label>
          <button
            type="button"
            disabled={isQueryActionDisabled({ ...actionDisabledBase, busy: generating })}
            onClick={handleGenerate}
            className="px-4 py-2 text-sm bg-indigo-600 text-white rounded-lg disabled:opacity-40"
          >
            {generating ? 'Generating…' : 'Generate answer'}
          </button>
          {generating ? (
            <button
              type="button"
              onClick={abortStream}
              className="rounded-lg border border-slate-300 px-4 py-2 text-sm font-medium text-slate-800 hover:bg-slate-50"
            >
              Stop
            </button>
          ) : null}
        </div>
        <p className="text-xs text-slate-500">{query.trim().length}/4000 characters</p>
      </div>
      {!searching && !generating && !error && !answer && passages.length === 0 && (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-sm text-slate-600">
          <p>Choose a library, enter a question, then generate an answer. Open a citation to see the source passage.</p>
          {user?.is_trial ? (
            <button
              type="button"
              className="mt-3 text-sm font-medium text-indigo-700 hover:underline"
              onClick={() => setQuery('What are Lumen Sample Company support hours?')}
            >
              Use the sample question
            </button>
          ) : null}
        </div>
      )}
      {(searching || generating) && (
        <p className="text-sm text-indigo-700" role="status">
          {generating ? 'Generating an answer from retrieved passages…' : 'Searching the library…'}
        </p>
      )}
      {error && (
        <p className="text-sm text-red-700 bg-red-50 border border-red-200 p-3 rounded-lg" role="alert">
          {error} Try the question again, or return to Home and start from the sample steps.
        </p>
      )}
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
          {!generating && faithfulness ? (
            <FaithfulnessBadge faithfulness={faithfulness} />
          ) : null}
          {!generating && agenticTrace ? (
            <AgenticTracePanel trace={agenticTrace} />
          ) : null}
          <AnswerSources
            sources={sources}
            results={resultRows}
            tone="indigo"
            onOpen={openCitedSource}
          />
          {openCitation ? (
            <p className="text-xs text-indigo-800" role="status">
              Opened citation {openCitation}. The matching passage is highlighted below.
            </p>
          ) : null}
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
            highlightSource={openCitation}
            onSelectPassage={(row) => {
              markOnboardingStep(user?.user_id, 'citation')
              setOpenCitation(row.source || '')
              setActiveCitation(row)
            }}
          />
        </details>
      )}
      <CitationPreviewDrawer
        open={Boolean(activeCitation)}
        onClose={() => setActiveCitation(null)}
        citation={activeCitation}
        projectId={activeCitation?.project_id || projectId}
        orgId={activeOrgId}
      />
    </div>
  )
}
