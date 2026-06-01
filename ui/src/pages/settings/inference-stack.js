/** Inference stack helpers for Settings UI. */

export function localStackLabel(cfg) {
  const preset = (cfg?.RETRIEVAL_PRESET || '').toLowerCase()
  if (preset === 'higher_accuracy') return 'Model-server · Higher-accuracy'
  if (preset === 'recommended') return 'Model-server · Recommended BGE'
  return 'Model-server · BGE'
}

export function activeIndexHint(_cfg) {
  return 'Index: vector_db / smartd_kb'
}

export const LOCAL_INDEX_NOTE =
  'Embeddings and rerank call dedicated model-server containers (EMBEDDING_SERVER_URL / RERANKER_SERVER_URL).'

export function productDeploymentSummary(_cfg) {
  return {
    title: 'Model-server inference',
    detail: 'Embed and rerank via HTTP model-server',
  }
}
