import { toast } from 'sonner'
import { consumeGenerateStream } from '../studio/stream-generate'
import { normalizeSearchResult } from '../studio/normalize-result'
import { searchProject, testSearch } from '../studio/api'
import { orgQuery, orgQueryStream } from '../studio/org-api'
import {
  buildFilterPayload,
  buildOrgQueryBody,
  buildProjectGenerateBody,
  buildSearchBody,
} from '../studio/query-contract'
import { resolveAnswerSources } from '../components/AnswerSources'

export { buildFilterPayload } from '../studio/query-contract'

export const applySearchResponse = (res, setters) => {
  const status = res.status || 'ok'
  setters.setSearchStatus(status)
  setters.setSearchMessage(res.message || '')
  setters.setBm25Stale(Boolean(res.metadata?.bm25_stale))
  setters.setPassages((res.results || []).map(normalizeSearchResult))
}

export const runSearchOnly = async ({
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
  maxResults = 8,
  setSearching,
  resetSearchFeedback,
  setError,
  setters,
}) => {
  if (!query.trim()) return
  if (useScope && orgStructureIncomplete) {
    toast.error(unplacedCopy.body)
    return
  }
  pushQuery(query.trim())
  setSearching(true)
  resetSearchFeedback()
  try {
    const trimmed = query.trim()
    let res
    if (useScope) {
      res = await orgQuery(
        activeOrgId,
        buildOrgQueryBody({
          query: trimmed,
          scopeNodeId,
          maxResults,
          generate: false,
          filters,
        }),
      )
    } else if (runningIds.has(projectId)) {
      res = await searchProject(
        projectId,
        buildSearchBody({ query: trimmed, maxResults, filters }),
      )
    } else {
      const body = buildSearchBody({ query: trimmed, maxResults, filters })
      res = await testSearch(projectId, body.query, body.max_results, buildFilterPayload(filters))
    }
    applySearchResponse(res, setters)
  } catch (e) {
    setError(e.message)
    toast.error(e.message)
  } finally {
    setSearching(false)
  }
}

export const runGenerate = async ({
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
  maxResults = 8,
  agentic = false,
  setGenerating,
  resetSearchFeedback,
  setAnswer,
  setSources,
  setResultRows,
  setFaithfulness,
  setAgenticTrace,
  setError,
  setters,
}) => {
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
  if (setFaithfulness) setFaithfulness(null)
  if (setAgenticTrace) setAgenticTrace(null)
  try {
    const trimmed = query.trim()
    const onDone = (payload) => {
      const rows = payload.results ?? []
      const generated = String(payload.answer || '').trim()
      if (generated) {
        setAnswer(generated)
      } else if (rows.length) {
        const top = normalizeSearchResult(rows[0])
        setAnswer(top.document ? `From ${top.source}: ${top.document}` : '')
      } else {
        setAnswer('')
      }
      setResultRows(rows)
      setSources(resolveAnswerSources(payload.sources, rows))
      if (setFaithfulness) setFaithfulness(payload.faithfulness ?? null)
      if (setAgenticTrace) setAgenticTrace(payload.agentic_trace ?? null)
      if (rows.length) {
        setters.setPassages(rows.map(normalizeSearchResult))
      }
      setters.setSearchStatus(payload.status ?? 'ok')
      setters.setSearchMessage(payload.message ?? '')
      setters.setBm25Stale(Boolean(payload.metadata?.bm25_stale))
    }
    const streamOptions = signal ? { signal } : {}
    const runner = useScope
      ? orgQueryStream(
          activeOrgId,
          buildOrgQueryBody({
            query: trimmed,
            scopeNodeId,
            maxResults,
            generate: true,
            filters,
            agentic,
          }),
          {
            onToken: (token) => setAnswer((prev) => prev + token),
            onDone,
            onError: (msg) => {
              setError(msg)
              toast.error(msg)
            },
          },
          streamOptions,
        )
      : consumeGenerateStream(
          `/api/projects/${encodeURIComponent(projectId)}/generate/stream`,
          buildProjectGenerateBody({ query: trimmed, maxResults, filters, agentic }),
          {
            onToken: (token) => setAnswer((prev) => prev + token),
            onDone,
            onError: (msg) => {
              setError(msg)
              toast.error(msg)
            },
          },
          streamOptions,
        )
    await runner
  } catch (e) {
    if (e.name === 'AbortError') {
      const message = 'Generation was cancelled or timed out'
      setError(message)
      toast.error(message)
      return
    }
    setError(e.message)
    toast.error(e.message)
  } finally {
    setGenerating(false)
  }
}
