import { useEffect, useRef, useState } from 'react'
import { useInferenceStack } from '../../context/InferenceStackContext'
import { benchProbeModel, benchValidateCombo } from '../../studio/bench-api'

const LABEL_STYLES = {
  compatible_new_index: 'bg-emerald-100 text-emerald-800',
  compatible_with_playground: 'bg-emerald-100 text-emerald-800',
  requires_reingest: 'bg-amber-100 text-amber-800',
  blocked_in_product: 'bg-red-100 text-red-800',
}

export const BenchModelLab = () => {
  const { cfg, loading: cfgLoading } = useInferenceStack()
  const [embeddingModel, setEmbeddingModel] = useState('')
  const [rerankerModel, setRerankerModel] = useState('')
  const [validateResult, setValidateResult] = useState(null)
  const [embedProbe, setEmbedProbe] = useState(null)
  const [probeBusy, setProbeBusy] = useState(false)
  const [validateBusy, setValidateBusy] = useState(false)
  const [error, setError] = useState('')
  const probeAbortRef = useRef(null)
  const validateAbortRef = useRef(null)

  useEffect(() => {
    if (cfg?.EMBEDDING_MODEL) setEmbeddingModel(cfg.EMBEDDING_MODEL)
    if (cfg?.RERANKER_MODEL) setRerankerModel(cfg.RERANKER_MODEL)
  }, [cfg?.EMBEDDING_MODEL, cfg?.RERANKER_MODEL])

  useEffect(() => {
    setValidateResult(null)
    setEmbedProbe(null)
    setError('')
  }, [embeddingModel, rerankerModel])

  useEffect(() => {
    return () => {
      probeAbortRef.current?.abort()
      validateAbortRef.current?.abort()
    }
  }, [])

  const handleProbeEmbed = async () => {
    if (!embeddingModel.trim()) return
    probeAbortRef.current?.abort()
    probeAbortRef.current = new AbortController()
    const { signal } = probeAbortRef.current
    setProbeBusy(true)
    setError('')
    try {
      const probe = await benchProbeModel(embeddingModel.trim(), false, { signal })
      setEmbedProbe(probe)
    } catch (e) {
      if (e.name === 'AbortError') return
      setError(e.message)
      setEmbedProbe(null)
    } finally {
      setProbeBusy(false)
    }
  }

  const handleValidate = async () => {
    if (!embeddingModel.trim() || !rerankerModel.trim()) return
    validateAbortRef.current?.abort()
    validateAbortRef.current = new AbortController()
    const { signal } = validateAbortRef.current
    setValidateBusy(true)
    setError('')
    try {
      const res = await benchValidateCombo(embeddingModel.trim(), rerankerModel.trim(), { signal })
      setValidateResult(res)
    } catch (e) {
      if (e.name === 'AbortError') return
      setError(e.message)
      setValidateResult(null)
    } finally {
      setValidateBusy(false)
    }
  }

  const busy = probeBusy || validateBusy
  const inputsReady = !cfgLoading && Boolean(cfg?.EMBEDDING_MODEL)

  return (
    <section className="space-y-4">
      <div>
        <h2 className="text-base font-semibold text-slate-900">Model lab</h2>
        <p className="text-sm text-slate-600 mt-1">
          Test embedding and reranker combinations before adding them to a product Search Stack.
          Incompatible dimension mixes are blocked in the product UI.
        </p>
      </div>
      {cfgLoading && (
        <p className="text-sm text-slate-500 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2">
          Loading inference stack…
        </p>
      )}
      <div className="grid gap-3 sm:grid-cols-2">
        <label className="block text-sm">
          <span className="text-slate-700 font-medium">Embedding model</span>
          <input
            type="text"
            className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-2 text-sm font-mono disabled:bg-slate-100"
            value={embeddingModel}
            onChange={(e) => setEmbeddingModel(e.target.value)}
            disabled={!inputsReady}
            aria-label="Embedding model id"
          />
        </label>
        <label className="block text-sm">
          <span className="text-slate-700 font-medium">Reranker model</span>
          <input
            type="text"
            className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-2 text-sm font-mono disabled:bg-slate-100"
            value={rerankerModel}
            onChange={(e) => setRerankerModel(e.target.value)}
            disabled={!inputsReady}
            aria-label="Reranker model id"
          />
        </label>
      </div>
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={busy || !inputsReady}
          onClick={handleProbeEmbed}
          className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50"
        >
          {probeBusy ? 'Probing…' : 'Probe embedding dims'}
        </button>
        <button
          type="button"
          disabled={busy || !inputsReady}
          onClick={handleValidate}
          className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg disabled:opacity-50"
        >
          {validateBusy ? 'Checking…' : 'Validate combination'}
        </button>
      </div>
      {error && <p className="text-sm text-red-700 bg-red-50 p-3 rounded-lg">{error}</p>}
      {embedProbe?.dimensions != null && (
        <p className="text-sm text-slate-700 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2">
          Probed embedding dims:{' '}
          <span className="font-mono font-medium text-slate-900">{embedProbe.dimensions}</span>
          {embedProbe.embedding_family && (
            <span className="text-slate-500 ml-2">({embedProbe.embedding_family})</span>
          )}
        </p>
      )}
      {validateResult?.labels?.length > 0 && (
        <div className="flex flex-wrap gap-2">
          {validateResult.labels.map((label) => (
            <span
              key={label}
              className={`text-xs px-2 py-1 rounded-full font-medium ${LABEL_STYLES[label] || 'bg-slate-100 text-slate-700'}`}
            >
              {label.replaceAll('_', ' ')}
            </span>
          ))}
        </div>
      )}
      {validateResult && (
        <dl className="text-sm grid sm:grid-cols-2 gap-2 bg-white border border-slate-200 rounded-xl p-4">
          <div>
            <dt className="text-slate-500">Embedding dimensions</dt>
            <dd className="font-mono text-slate-900">{validateResult.embedding_dimensions ?? '—'}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Stored index dimensions</dt>
            <dd className="font-mono text-slate-900">{validateResult.stored_dimensions ?? '—'}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Playground chunks</dt>
            <dd className="font-mono text-slate-900">{validateResult.playground_chunk_count ?? 0}</dd>
          </div>
          <div>
            <dt className="text-slate-500">Blocked in product UI</dt>
            <dd className="font-mono text-slate-900">{validateResult.product_would_block ? 'yes' : 'no'}</dd>
          </div>
        </dl>
      )}
      {(validateResult?.pairing_issues?.length > 0 || validateResult?.fingerprint_issues?.length > 0) && (
        <ul className="text-sm space-y-2">
          {[...(validateResult.pairing_issues || []), ...(validateResult.fingerprint_issues || [])].map((issue, i) => (
            <li key={i} className="bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 text-amber-900">
              <span className="font-medium">{issue.code}</span>: {issue.message}
            </li>
          ))}
        </ul>
      )}
    </section>
  )
}
