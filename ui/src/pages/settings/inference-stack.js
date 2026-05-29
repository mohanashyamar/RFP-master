/** Shared local vs cloud inference stack helpers for Settings UI. */

export function isCloudStack(cfg) {
  return (cfg?.CLOUD_INFERENCE_ENABLED || 'false').toLowerCase() === 'true'
}

export function isTirStack(cfg) {
  return isCloudStack(cfg) && (cfg?.TIR_ENABLED || 'false').toLowerCase() === 'true'
}

export function localStackLabel(cfg) {
  const preset = (cfg?.RETRIEVAL_PRESET || '').toLowerCase()
  if (preset === 'higher_accuracy') return 'Local · Higher-accuracy BGE'
  if (preset === 'recommended') return 'Local · Recommended BGE'
  return 'Local · BGE on-device'
}

export function cloudStackLabel(cfg) {
  if (isTirStack(cfg)) {
    const rerank = (cfg?.RERANK_PROVIDER || '').toLowerCase()
    if (rerank === 'gemini') return 'Cloud · TIR embed + Gemini rerank'
    if (rerank === 'jina') return 'Cloud · TIR embed + Jina rerank'
    return 'Cloud · TIR embed + rerank'
  }
  const embed = (cfg?.EMBEDDING_PROVIDER || '').toLowerCase()
  const rerank = (cfg?.RERANK_PROVIDER || '').toLowerCase()
  if (embed === 'gemini' && rerank === 'gemini') return 'Cloud · Gemini embed + rerank'
  if (embed === 'gemini' && rerank === 'jina') return 'Cloud · Gemini embed + Jina rerank'
  return 'Cloud · remote providers'
}

export function activeIndexHint(cfg) {
  return isCloudStack(cfg)
    ? 'Index: vector_db_cloud / smartd_kb_cloud'
    : 'Index: vector_db / smartd_kb'
}

export const LOCAL_INDEX_NOTE = 'Sensitive / production data — embeddings and rerank stay on this machine.'
export const CLOUD_INDEX_NOTE = 'Testing only — separate cloud index; re-ingest after enabling cloud mode.'

/** Vendor/tenant product UI — no filesystem paths or BGE stack labels. */
export function productDeploymentSummary(cfg) {
  const cloudOn = isCloudStack(cfg)
  if (cloudOn) {
    return {
      title: 'Remote inference',
      detail: 'Cloud providers enabled for this deployment',
    }
  }
  return {
    title: 'On-server inference',
    detail: 'Models run on this deployment',
  }
}
