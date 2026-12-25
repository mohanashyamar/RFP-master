import PropTypes from 'prop-types'
import { useState } from 'react'
import { toast } from 'sonner'
import { AnswerSources, resolveAnswerSources } from '../../components/AnswerSources'
import { CopyButton } from '../../components/CopyButton'
import { useStreamAbort } from '../../hooks/useStreamAbort'
import { buildProjectGenerateBody } from '../../studio/query-contract'
import { consumeGenerateStream } from '../../studio/stream-generate'

function getGenerationStatusBadgeClass(generationEnabled, llmConfigured) {
  if (generationEnabled && llmConfigured) {
    return 'bg-emerald-100 text-emerald-800'
  }
  return 'bg-slate-100 text-slate-600'
}

function getGenerationStatusLabel(generationEnabled, llmConfigured) {
  if (generationEnabled && llmConfigured) {
    return 'Generation configured'
  }
  if (generationEnabled) {
    return 'LLM not configured'
  }
  return 'Generation disabled in pipeline'
}

function chunkListKey(chunk) {
  if (chunk.chunk_id) {
    return chunk.chunk_id
  }
  const source = chunk.source ?? 'unknown'
  const page = chunk.page ?? ''
  const score = chunk.rerank_score ?? ''
  return `${source}-${page}-${score}`
}

export function OperateGeneratePreview({
  projectId,
  generationEnabled,
  llmConfigured,
  onStreamDone,
  embedded = false,
}) {
  const [question, setQuestion] = useState('')
  const [answer, setAnswer] = useState('')
  const [chunks, setChunks] = useState([])
  const [sources, setSources] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const { beginStream, endStream } = useStreamAbort()

  const handleGenerate = async () => {
    if (!projectId || !question.trim()) return
    const signal = beginStream()
    setBusy(true)
    setError('')
    setAnswer('')
    setChunks([])
    setSources([])
    try {
      await consumeGenerateStream(
        `/api/projects/${encodeURIComponent(projectId)}/generate/stream`,
        buildProjectGenerateBody({ query: question.trim(), maxResults: 5 }),
        {
          onToken: (token) => setAnswer((prev) => prev + token),
          onDone: (payload) => {
            const rows = payload.results ?? payload.chunks ?? []
            setAnswer(payload.answer ?? '')
            setChunks(rows)
            setSources(resolveAnswerSources(payload.sources, rows))
            onStreamDone?.(payload)
          },
          onError: (msg) => {
            setError(msg)
            toast.error(msg)
          },
        },
        { signal },
      )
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
      endStream()
      setBusy(false)
    }
  }

  const statusBadgeClass = getGenerationStatusBadgeClass(generationEnabled, llmConfigured)
  const statusLabel = getGenerationStatusLabel(generationEnabled, llmConfigured)

  return (
    <section className={embedded ? 'space-y-3' : 'border rounded-xl p-4 bg-white space-y-3'}>
      <div className="flex flex-wrap items-center gap-2">
        <h3 className="font-medium text-slate-900">Test answer generation</h3>
        <span className={`text-xs px-2 py-0.5 rounded-full ${statusBadgeClass}`}>
          {statusLabel}
        </span>
      </div>
      <input
        type="text"
        className="w-full border rounded-lg px-3 py-2 text-sm"
        value={question}
        onChange={(e) => setQuestion(e.target.value)}
        placeholder="Question for full RAG answer…"
        aria-label="Generation test question"
        onKeyDown={(e) => e.key === 'Enter' && !busy && handleGenerate()}
      />
      <button
        type="button"
        disabled={busy || !question.trim() || !generationEnabled || !llmConfigured}
        onClick={handleGenerate}
        className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg disabled:opacity-50"
      >
        {busy ? 'Generating…' : 'Generate answer'}
      </button>
      <p className="text-xs text-slate-500">Uses up to 5 retrieved passages.</p>
      {error && <p className="text-sm text-red-700 bg-red-50 p-2 rounded" role="alert">{error}</p>}
      {(answer || busy) && (
        <div className="text-sm space-y-2">
          <div className="flex items-center justify-between gap-2">
            <p className="font-medium text-slate-800">Answer</p>
            <CopyButton text={answer} label="Copy answer" />
          </div>
          <p className="whitespace-pre-wrap text-slate-700">
            {answer || (busy ? '…' : '')}
            {busy && <span className="inline-block w-2 h-4 bg-indigo-300 animate-pulse ml-0.5 align-middle" />}
          </p>
          <AnswerSources sources={sources} results={chunks} />
          {chunks.length > 0 && (
            <details className="text-xs text-slate-600">
              <summary className="cursor-pointer">{chunks.length} retrieved chunks</summary>
              <ul className="mt-2 space-y-1 list-disc pl-4">
                {chunks.map((c) => (
                  <li key={chunkListKey(c)}>
                    {c.source} p.{c.page ?? '—'} (score {c.rerank_score?.toFixed?.(3) ?? '—'})
                  </li>
                ))}
              </ul>
            </details>
          )}
        </div>
      )}
    </section>
  )
}

OperateGeneratePreview.propTypes = {
  projectId: PropTypes.string,
  generationEnabled: PropTypes.bool,
  llmConfigured: PropTypes.bool,
  onStreamDone: PropTypes.func,
  embedded: PropTypes.bool,
}
