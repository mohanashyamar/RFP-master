/** Inference stack helpers for Settings UI. */

export function localStackLabel(cfg) {
  const preset = (cfg?.RETRIEVAL_PRESET || '').toLowerCase()
  if (preset === 'higher_accuracy') return 'On-server · Higher-accuracy BGE'
  if (preset === 'recommended') return 'On-server · Recommended BGE'
  return 'On-server · BGE'
}

export function activeIndexHint(_cfg) {
  return 'Index: vector_db / smartd_kb'
}

export const LOCAL_INDEX_NOTE = 'Embeddings and rerank run on this server.'

export function productDeploymentSummary(_cfg) {
  return {
    title: 'On-server inference',
    detail: 'Models run on this deployment',
  }
}
