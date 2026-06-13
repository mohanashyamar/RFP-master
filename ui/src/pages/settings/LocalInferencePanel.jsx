import PropTypes from 'prop-types'
import { useEffect, useState } from 'react'
import { getActiveOrgId } from '../../lib/active-org-id'
import { listActiveModels, formatModelDropdownLabel, mapCatalogRowToUiModel } from '../../studio/model-catalog-api'

const LOCAL_INDEX_NOTE =
  'Embeddings and rerank call dedicated model-server containers (EMBEDDING_SERVER_URL / RERANKER_SERVER_URL).'

function inferenceProviderForRow(row) {
  const cloud = (row?.cloud_inference_provider || '').trim().toLowerCase()
  if (cloud) return cloud
  return 'model_server'
}

function queryFamilyForRow(row) {
  const style = (row?.query_style || '').trim().toLowerCase()
  if (style === 'bge' || style === 'plain') return style
  const family = (row?.embedding_family || '').trim().toLowerCase()
  if (family === 'bge') return 'bge'
  return 'plain'
}

export function LocalInferencePanel({ cfg, setCfg }) {
  const [embeddingModels, setEmbeddingModels] = useState([])
  const [rerankerModels, setRerankerModels] = useState([])
  const [loadError, setLoadError] = useState(null)

  useEffect(() => {
    let cancelled = false
    const orgId = getActiveOrgId() || null
    Promise.all([
      listActiveModels('offline_embedding', orgId),
      listActiveModels('offline_reranking', orgId),
    ])
      .then(([embedRes, rerankRes]) => {
        if (cancelled) return
        setEmbeddingModels(embedRes.models || [])
        setRerankerModels(rerankRes.models || [])
        setLoadError(null)
      })
      .catch((err) => {
        if (!cancelled) {
          setLoadError(err?.message || 'Failed to load model catalog')
        }
      })
    return () => {
      cancelled = true
    }
  }, [])

  const handleEmbeddingChange = (repoId) => {
    const row = embeddingModels.find((m) => m.repo_id === repoId)
    const next = {
      ...cfg,
      EMBEDDING_MODEL: repoId,
      EMBEDDING_INFERENCE_PROVIDER: inferenceProviderForRow(row),
    }
    if (row) {
      next.EMBEDDING_QUERY_FAMILY = queryFamilyForRow(row)
      if (row.recommended_chunk_tokens) {
        next.INGEST_CHUNK_SIZE_TOKENS = String(row.recommended_chunk_tokens)
      }
      if (row.recommended_overlap_tokens) {
        next.INGEST_CHUNK_OVERLAP_TOKENS = String(row.recommended_overlap_tokens)
      }
    }
    setCfg(next)
  }

  const handleRerankerChange = (repoId) => {
    const row = rerankerModels.find((m) => m.repo_id === repoId)
    setCfg({
      ...cfg,
      RERANKER_MODEL: repoId,
      RERANKER_INFERENCE_PROVIDER: inferenceProviderForRow(row),
    })
  }

  const isCloudProvider =
    ['jina_cloud', 'cohere_cloud'].includes((cfg.EMBEDDING_INFERENCE_PROVIDER || '').toLowerCase())
    || ['jina_cloud', 'cohere_cloud'].includes((cfg.RERANKER_INFERENCE_PROVIDER || '').toLowerCase())

  return (
    <div className="space-y-4">
      <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2 leading-relaxed">
        <strong className="font-medium">Retrieval models</strong> — {LOCAL_INDEX_NOTE}
      </p>
      <div className="rounded-lg border border-emerald-200 bg-emerald-50/80 px-3 py-3 space-y-3">
        <p className="text-xs font-semibold text-emerald-900">Embedding and reranker</p>
        <p className="text-xs text-emerald-800 leading-relaxed">
          Choose models independently from the active catalog. Save settings after changing models;
          re-ingest when the embedding model changes.
        </p>
        {loadError && (
          <p className="text-xs text-red-700" role="alert">
            {loadError}
          </p>
        )}
        <div className="grid gap-3 sm:grid-cols-2">
          <div>
            <label className="block text-xs font-medium text-slate-700" htmlFor="settings-embedding-model">
              Embedding model
            </label>
            <select
              id="settings-embedding-model"
              value={cfg.EMBEDDING_MODEL || ''}
              onChange={(e) => handleEmbeddingChange(e.target.value)}
              className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-2 text-sm bg-white"
              disabled={!embeddingModels.length}
            >
              {!cfg.EMBEDDING_MODEL && <option value="">Select embedding model</option>}
              {embeddingModels.map((row) => (
                <option key={row.repo_id} value={row.repo_id}>
                  {formatModelDropdownLabel(mapCatalogRowToUiModel(row, 'embedding'))}
                </option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-xs font-medium text-slate-700" htmlFor="settings-reranker-model">
              Reranker model
            </label>
            <select
              id="settings-reranker-model"
              value={cfg.RERANKER_MODEL || ''}
              onChange={(e) => handleRerankerChange(e.target.value)}
              className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-2 text-sm bg-white"
              disabled={!rerankerModels.length}
            >
              {!cfg.RERANKER_MODEL && <option value="">Select reranker model</option>}
              {rerankerModels.map((row) => (
                <option key={row.repo_id} value={row.repo_id}>
                  {formatModelDropdownLabel(mapCatalogRowToUiModel(row, 'rerank'))}
                </option>
              ))}
            </select>
          </div>
        </div>
      </div>
      {isCloudProvider && (
        <p className="text-xs text-sky-800 bg-sky-50 border border-sky-200 rounded-lg px-3 py-2 leading-relaxed">
          Cloud embedding and reranking require a per-organization API key. Connect models under
          {' '}
          <strong className="font-medium">Platform → Organization defaults → Cloud inference models</strong>.
        </p>
      )}
      <div className="rounded-lg border border-slate-200 bg-slate-50 px-3 py-2.5 text-xs text-slate-700">
        <p className="font-medium text-slate-900">Active models</p>
        <p className="mt-1 font-mono text-[11px] text-slate-600">
          {cfg.EMBEDDING_MODEL || '—'} · {cfg.RERANKER_MODEL || '—'}
        </p>
      </div>
    </div>
  )
}

LocalInferencePanel.propTypes = {
  cfg: PropTypes.object.isRequired,
  setCfg: PropTypes.func.isRequired,
}
