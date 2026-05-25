import PropTypes from 'prop-types'
import { useEffect, useRef, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { requestJson } from '../lib/api-client'
import { benchGenerate, benchSearch, benchStatus } from '../studio/bench-api'
import { consumeGenerateStream } from '../studio/stream-generate'
import { AnswerSources, resolveAnswerSources } from '../components/AnswerSources'
import { CopyButton } from '../components/CopyButton'
import { QueryHistoryList } from '../components/QueryHistoryList'
import { useQueryHistory } from '../hooks/useQueryHistory'
import { MetadataFilterSelect } from './studio/MetadataFilterSelect'
import { openSettingsRetrieval } from './settings/settings-navigation'
import { CORPUS_TAG_FIELDS } from '../studio/copy'

const emptyFilters = () => ({
  filter_source: '',
  filter_doc_type: '',
  filter_team: '',
  filter_doc_year: '',
  filter_corpus_type: '',
  filter_business_unit: '',
})

const buildFilterBody = (filters) => {
  const body = {}
  Object.entries(filters).forEach(([key, value]) => {
    const text = String(value || '').trim()
    if (text) body[key] = text
  })
  return body
}

function getScoreBadgeClass(pct) {
  if (pct >= 70) return 'bg-green-50 text-green-700'
  if (pct >= 40) return 'bg-amber-50 text-amber-700'
  return 'bg-slate-50 text-slate-500'
}

function formatResultsHeading(resultsLength, searchStatus) {
  if (resultsLength > 0) {
    const suffix = resultsLength === 1 ? '' : 's'
    return `${resultsLength} result${suffix} retrieved`
  }
  if (searchStatus === 'no_match') {
    return 'No results above confidence threshold.'
  }
  return 'No results found.'
}

function formatCandidateLabel(count) {
  const suffix = count === 1 ? '' : 's'
  return `${count} low-confidence candidate${suffix} (below threshold)`
}

function resultCardKey(result, index) {
  return result.chunk_id || `${result.source}-${result.page}-${index}`
}

const searchResultShape = PropTypes.shape({
  document: PropTypes.string,
  source: PropTypes.string,
  page: PropTypes.oneOfType([PropTypes.string, PropTypes.number]),
  rerank_score: PropTypes.number,
  doc_type: PropTypes.string,
  chunk_id: PropTypes.string,
})

function ScoreBadge({ score, label }) {
  if (score == null) return null
  const pct = Math.round(score * 1000) / 10
  const color = getScoreBadgeClass(pct)
  return (
    <span className={`text-xs px-1.5 py-0.5 rounded font-medium ${color}`}>
      {label} {pct}%
    </span>
  )
}

ScoreBadge.propTypes = {
  score: PropTypes.number,
  label: PropTypes.string.isRequired,
}

function ResultCard({ result, index }) {
  const [expanded, setExpanded] = useState(false)
  const preview = result.document?.slice(0, 240)
  const hasMore = (result.document?.length ?? 0) > 240

  return (
    <div className="bg-white border border-slate-200 rounded-xl p-4">
      <div className="flex items-start justify-between gap-3">
        <div className="flex items-center gap-2 min-w-0">
          <span className="text-xs font-medium text-slate-400 flex-shrink-0">#{index + 1}</span>
          <span className="text-sm font-medium text-slate-800 truncate">{result.source}</span>
          {result.page && result.page !== '?' && (
            <span className="text-xs text-slate-400 flex-shrink-0">p. {result.page}</span>
          )}
        </div>
        <div className="flex items-center gap-1.5 flex-shrink-0">
          <ScoreBadge score={result.rerank_score} label="relevance" />
          {result.doc_type && (
            <span className="text-xs bg-slate-100 text-slate-500 px-1.5 py-0.5 rounded font-mono uppercase">
              {result.doc_type}
            </span>
          )}
        </div>
      </div>
      <p className="text-sm text-slate-600 mt-2 leading-relaxed">
        {expanded ? result.document : preview}
        {hasMore && !expanded && '…'}
      </p>
      {hasMore && (
        <button onClick={() => setExpanded(v => !v)}
          className="text-xs text-indigo-500 hover:underline mt-1">
          {expanded ? 'Show less' : 'Show more'}
        </button>
      )}
    </div>
  )
}

ResultCard.propTypes = {
  result: searchResultShape.isRequired,
  index: PropTypes.number.isRequired,
}

export default function Search({ playgroundMode = false }) {
  const [query,        setQuery]        = useState('')
  const [maxResults,   setMaxResults]   = useState(5)
  const [results,      setResults]      = useState(null)
  const [debugResults, setDebugResults] = useState([])
  const [searchStatus, setSearchStatus] = useState(null)
  const [answer,       setAnswer]       = useState(null)
  const [sources,      setSources]      = useState([])
  const [searching,    setSearching]    = useState(false)
  const [generating,   setGenerating]   = useState(false)
  const [error,        setError]        = useState(null)
  const [genError,     setGenError]     = useState(null)
  const [filters,      setFilters]      = useState(emptyFilters)
  const [activeProjectId, setActiveProjectId] = useState(null)
  const [filtersOpen,  setFiltersOpen]  = useState(false)
  const generateAbortRef = useRef(null)
  const historyKey = playgroundMode ? 'bench-search-queries' : `product-search-${activeProjectId || 'none'}`
  const { history, pushQuery, clearHistory } = useQueryHistory(historyKey)

  const { data: projectsData } = useQuery({
    queryKey: ['active-project'],
    queryFn: () => requestJson('/api/projects'),
    enabled: !playgroundMode,
  })

  useEffect(() => {
    if (playgroundMode) {
      benchStatus()
        .then((d) => {
          setActiveProjectId(d.ready ? 'playground' : null)
        })
        .catch(() => setActiveProjectId(null))
      return
    }
    setActiveProjectId(projectsData?.active_project_id || null)
  }, [playgroundMode, projectsData])

  const handleSearch = async () => {
    if (!query.trim()) return
    pushQuery(query.trim())
    setSearching(true)
    setError(null)
    setResults(null)
    setDebugResults([])
    setSearchStatus(null)
    setAnswer(null)
    try {
      const body = { query: query.trim(), max_results: maxResults, ...buildFilterBody(filters) }
      const data = playgroundMode
        ? await benchSearch(body)
        : await requestJson('/api/search', { method: 'POST', body: JSON.stringify(body) })
      setResults(data.results ?? [])
      setDebugResults(data.debug_results ?? [])
      setSearchStatus(data.status ?? null)
    } catch (err) {
      setError(err.message || 'Cannot reach API. Is the server running?')
    }
    setSearching(false)
  }

  const handleGenerate = async () => {
    if (!query.trim()) return
    pushQuery(query.trim())
    generateAbortRef.current?.abort()
    const controller = new AbortController()
    generateAbortRef.current = controller
    setGenerating(true)
    setGenError(null)
    setAnswer('')
    setSources([])
    try {
      const body = { question: query.trim(), max_results: maxResults, ...buildFilterBody(filters) }
      if (playgroundMode) {
        const data = await benchGenerate(body, { signal: controller.signal })
        setAnswer(data.answer)
        const rows = data.results ?? []
        setSources(resolveAnswerSources(data.sources, rows))
        if (rows.length) setResults(rows)
      } else {
        let streamed = ''
        await consumeGenerateStream(
          '/api/generate/stream',
          body,
          {
            onToken: (token) => {
              streamed += token
              setAnswer(streamed)
            },
            onDone: (payload) => {
              const rows = payload.results ?? []
              setAnswer(payload.answer ?? streamed)
              setSources(resolveAnswerSources(payload.sources, rows))
              if (rows.length) setResults(rows)
            },
            onError: (msg) => {
              throw new Error(msg)
            },
          },
          { signal: controller.signal },
        )
      }
    } catch (err) {
      if (err.name !== 'AbortError') {
        setGenError(err.message || 'Cannot reach API. Is the server running?')
      }
    }
    setGenerating(false)
    generateAbortRef.current = null
  }

  const handleKeyDown = (e) => {
    if (e.key === 'Enter' && (e.ctrlKey || e.metaKey)) handleSearch()
  }

  return (
    <div className="space-y-5">
      {playgroundMode && (
        <p className="text-xs text-slate-600 bg-slate-100 border border-slate-200 rounded-lg px-3 py-2">
          Search uses the isolated playground index at <code className="text-xs">vector_db/_bench</code>.
          Upload sample files on the Playground corpus tab, then Ingest.
        </p>
      )}
      {!playgroundMode && !activeProjectId && (
        <div className="bg-amber-50 border border-amber-200 rounded-lg px-4 py-3 text-sm text-amber-900">
          No active library. Apply a project in <strong>Libraries → Operate</strong> before using product search.
        </div>
      )}
      {!playgroundMode && activeProjectId && (
        <p className="text-xs text-slate-500">
          Active library: <span className="font-medium text-slate-700">{activeProjectId}</span>
        </p>
      )}
      {playgroundMode && activeProjectId && (
        <p className="text-xs text-slate-500">
          Playground index: <span className="font-medium text-slate-700">ready</span>
        </p>
      )}
      <div className="bg-white border border-slate-200 rounded-xl p-4">
        <button
          type="button"
          onClick={() => setFiltersOpen((v) => !v)}
          className="text-xs font-medium text-slate-700"
          aria-expanded={filtersOpen}
        >
          Metadata filters {filtersOpen ? '▾' : '▸'}
        </button>
        {filtersOpen && (
          <div className="grid gap-3 sm:grid-cols-2 mt-3">
            <label className="block text-xs">
              <span className="text-slate-600">Source file</span>
              <input
                type="text"
                value={filters.filter_source}
                onChange={(e) => setFilters((f) => ({ ...f, filter_source: e.target.value }))}
                className="mt-1 w-full border border-slate-200 rounded px-2 py-1.5"
              />
            </label>
            <label className="block text-xs">
              <span className="text-slate-600">Document type</span>
              <input
                type="text"
                value={filters.filter_doc_type}
                onChange={(e) => setFilters((f) => ({ ...f, filter_doc_type: e.target.value }))}
                className="mt-1 w-full border border-slate-200 rounded px-2 py-1.5"
              />
            </label>
            {!playgroundMode && activeProjectId ? (
              <>
                <MetadataFilterSelect
                  projectId={activeProjectId}
                  field="doc_type"
                  label="Document type"
                  value={filters.filter_doc_type}
                  onChange={(v) => setFilters((f) => ({ ...f, filter_doc_type: v }))}
                />
                {CORPUS_TAG_FIELDS.map(({ key, label }) => {
                  const field = `filter_${key}`
                  return (
                    <MetadataFilterSelect
                      key={field}
                      projectId={activeProjectId}
                      field={key}
                      label={label}
                      value={filters[field] || ''}
                      onChange={(v) => setFilters((f) => ({ ...f, [field]: v }))}
                    />
                  )
                })}
              </>
            ) : (
              CORPUS_TAG_FIELDS.map(({ key, label }) => {
                const field = `filter_${key}`
                return (
                  <label key={field} className="block text-xs">
                    <span className="text-slate-600">{label}</span>
                    <input
                      type="text"
                      value={filters[field] || ''}
                      onChange={(e) => setFilters((f) => ({ ...f, [field]: e.target.value }))}
                      className="mt-1 w-full border border-slate-200 rounded px-2 py-1.5"
                    />
                  </label>
                )
              })
            )}
          </div>
        )}
      </div>
      <QueryHistoryList history={history} onSelect={setQuery} onClear={clearHistory} />
      <div className="bg-white border border-slate-200 rounded-xl p-5">
        <label htmlFor="search-query" className="text-xs font-medium text-slate-700 block mb-2">
          Query
        </label>
        <textarea
          id="search-query"
          value={query}
          onChange={e => setQuery(e.target.value)}
          onKeyDown={handleKeyDown}
          rows={3}
          placeholder="Ask a question about your RFP documents…"
          className="w-full px-3 py-2.5 text-sm border border-slate-200 rounded-lg bg-slate-50 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:bg-white resize-none placeholder:text-slate-300"
        />
        <div className="flex items-center justify-between mt-3">
          <div className="flex items-center gap-2">
            <label htmlFor="search-max-results" className="text-xs text-slate-500">
              Results:
            </label>
            <select
              id="search-max-results"
              value={maxResults}
              onChange={e => setMaxResults(Number(e.target.value))}
              className="text-xs border border-slate-200 rounded px-2 py-1 bg-white focus:outline-none focus:ring-1 focus:ring-indigo-400"
            >
              {[3, 5, 8, 10, 15].map(n => <option key={n} value={n}>{n}</option>)}
            </select>
            <span className="text-xs text-slate-300">· Ctrl+Enter to search</span>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={handleSearch}
              disabled={searching || !query.trim()}
              className="px-4 py-2 bg-slate-800 text-white text-xs font-medium rounded-lg hover:bg-slate-900 disabled:opacity-40 transition-colors"
            >
              {searching ? (
                <span className="flex items-center gap-1.5">
                  <span className="w-3 h-3 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                  <span>Searching…</span>
                </span>
              ) : (
                <span>Search</span>
              )}
            </button>
            <button
              onClick={handleGenerate}
              disabled={generating || !query.trim()}
              className="px-4 py-2 bg-indigo-600 text-white text-xs font-medium rounded-lg hover:bg-indigo-700 disabled:opacity-40 transition-colors"
            >
              {generating ? (
                <span className="flex items-center gap-1.5">
                  <span className="w-3 h-3 border-2 border-white/30 border-t-white rounded-full animate-spin" />
                  <span>Generating…</span>
                </span>
              ) : (
                <span>Generate Answer</span>
              )}
            </button>
          </div>
        </div>
      </div>

      {/* Error states */}
      {error && (
        <div className="bg-red-50 border border-red-200 rounded-lg px-4 py-3 text-sm text-red-700">{error}</div>
      )}

      {/* Generated answer */}
      {genError && (
        <div className="bg-red-50 border border-red-200 rounded-lg px-4 py-3 text-sm text-red-700">
          <span className="font-medium">Generation failed: </span>{genError}
        </div>
      )}

      {(answer || generating) && (
        <div className="bg-indigo-50 border border-indigo-100 rounded-xl p-5">
          <div className="flex items-center justify-between mb-3 gap-2">
            <p className="text-xs font-semibold text-indigo-700 uppercase tracking-wide">Generated Answer</p>
            <CopyButton text={answer} label="Copy answer" />
          </div>
          <p className="text-sm text-slate-800 leading-relaxed whitespace-pre-wrap">
            {answer || (generating ? '…' : '')}
          </p>
          <AnswerSources sources={sources} results={results} tone="indigo" />
        </div>
      )}

      {/* Search results */}
      {results !== null && (
        <div className="space-y-4">
          {/* Confident results */}
          <div>
            <p className="text-xs font-medium text-slate-500 mb-3">
              {formatResultsHeading(results.length, searchStatus)}
            </p>
            {results.length === 0 && searchStatus === 'no_match' && (
              <p className="text-xs text-indigo-700 bg-indigo-50 border border-indigo-100 rounded-lg px-3 py-2 mb-3">
                Try a more permissive tuning preset, or lower the confidence threshold.{' '}
                <button
                  type="button"
                  onClick={openSettingsRetrieval}
                  className="font-medium underline hover:text-indigo-900"
                >
                  Open Retrieval Settings
                </button>
              </p>
            )}
            {results.length > 0 && (
              <div className="space-y-3">
                {results.map((r, i) => (
                  <ResultCard key={resultCardKey(r, i)} result={r} index={i} />
                ))}
              </div>
            )}
          </div>

          {/* Low-confidence debug candidates */}
          {debugResults.length > 0 && (
            <details className="group">
              <summary className="cursor-pointer list-none">
                <div className="flex items-center gap-2 py-2">
                  <span className="text-xs font-medium text-amber-600 bg-amber-50 border border-amber-200 px-2 py-0.5 rounded">
                    {formatCandidateLabel(debugResults.length)}
                  </span>
                  <span className="text-xs text-slate-400 group-open:hidden">▸ expand to inspect</span>
                  <span className="text-xs text-slate-400 hidden group-open:inline">▾ collapse</span>
                </div>
              </summary>
              <div className="space-y-3 mt-2 opacity-60">
                {debugResults.map((r, i) => (
                  <ResultCard key={resultCardKey(r, i)} result={r} index={i} />
                ))}
              </div>
              <p className="text-xs text-amber-700 bg-amber-50 border border-amber-200 rounded px-3 py-2 mt-2">
                These chunks were retrieved but scored below the confidence threshold — they were NOT used for generation.
                If relevant content appears here, try the Permissive preset in{' '}
                <button type="button" onClick={openSettingsRetrieval} className="font-medium underline">
                  <span>Retrieval Settings.</span>
                </button>
              </p>
            </details>
          )}
        </div>
      )}
    </div>
  )
}

Search.propTypes = {
  playgroundMode: PropTypes.bool,
}
