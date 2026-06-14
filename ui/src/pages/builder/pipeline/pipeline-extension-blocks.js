/**
 * Optional pipeline extension nodes (map to core block settings when on the active path).
 */

export const OPTIONAL_PIPELINE_BLOCKS = [
  {
    id: 'enrich',
    label: 'AI Enrich',
    hint: 'Metadata enrichment on sources',
    parentBlock: 'ingest',
    defaultPosition: { x: 120, y: 120 },
    splice: { from: 'ingest', to: 'chunk' },
    activation: { block: 'ingest', patch: { enrich: true } },
  },
  {
    id: 'semantic_chunk',
    label: 'Semantic chunker',
    hint: 'Embedding-based chunk boundaries',
    parentBlock: 'chunk',
    defaultPosition: { x: 280, y: 120 },
    splice: { from: 'ingest', to: 'retrieve', skip: 'chunk' },
    activation: { block: 'chunk', patch: { chunker_strategy: 'semantic' } },
  },
  {
    id: 'multi_hop',
    label: 'Multi-hop',
    hint: 'Sub-query decomposition',
    parentBlock: 'retrieve',
    defaultPosition: { x: 440, y: 120 },
    splice: { from: 'chunk', to: 'retrieve' },
    activation: { block: 'retrieve', patch: { multi_hop_mode: 'on' } },
  },
  {
    id: 's3_connector',
    label: 'S3 source',
    hint: 'Stage documents from an S3 bucket prefix',
    parentBlock: 'ingest',
    defaultPosition: { x: 120, y: 200 },
    splice: { from: 'ingest', to: 'chunk' },
    activation: { block: 'ingest', patch: { sources: 's3' } },
  },
  {
    id: 'query_router',
    label: 'Query router',
    hint: 'Route queries to retrieval profiles',
    parentBlock: 'retrieve',
    defaultPosition: { x: 440, y: 200 },
    splice: { from: 'chunk', to: 'retrieve' },
    activation: { block: 'retrieve', patch: { query_routing_mode: 'on' } },
  },
  {
    id: 'elastic_sparse',
    label: 'Elasticsearch',
    hint: 'Elasticsearch sparse leg (requires ELASTICSEARCH_URL)',
    parentBlock: 'retrieve',
    defaultPosition: { x: 440, y: 280 },
    splice: { from: 'chunk', to: 'retrieve' },
    activation: {
      block: 'retrieve',
      patch: { retrieval_providers: ['chroma-dense', 'bm25-sparse', 'elastic-sparse'] },
    },
  },
]

export function mergeIngestSources(ingestBlock, sourceId) {
  const block = ingestBlock || {}
  const raw = block.sources
  if (Array.isArray(raw)) {
    if (raw.includes(sourceId)) return { sources: raw }
    return { sources: [...raw, sourceId] }
  }
  if (typeof raw === 'string') {
    const parts = raw.split(',').map((s) => s.trim()).filter(Boolean)
    if (parts.includes(sourceId)) return { sources: raw }
    return { sources: [...parts, sourceId].join(',') }
  }
  return { sources: [sourceId] }
}

export function resolveOptionalActivationPatch(def, blocks) {
  if (!def?.activation) return null
  const { block, patch } = def.activation
  if (def.id === 's3_connector') {
    return { block, patch: mergeIngestSources(blocks?.ingest, 's3') }
  }
  if (def.id === 'elastic_sparse') {
    const existing = blocks?.retrieve?.retrieval_providers
    const base = Array.isArray(existing) && existing.length
      ? [...existing]
      : ['chroma-dense', 'bm25-sparse']
    if (!base.includes('elastic-sparse')) base.push('elastic-sparse')
    return { block, patch: { retrieval_providers: base } }
  }
  return { block, patch }
}

export const OPTIONAL_BLOCK_IDS = OPTIONAL_PIPELINE_BLOCKS.map((b) => b.id)

export function getOptionalBlockDef(blockId) {
  return OPTIONAL_PIPELINE_BLOCKS.find((b) => b.id === blockId)
}

export function getInspectorBlockId(blockId) {
  const optional = getOptionalBlockDef(blockId)
  return optional?.parentBlock || blockId
}

export function listOptionalBlocksOnCanvas(design) {
  const ids = new Set((design?.canvas?.nodes || []).map((n) => n.id))
  return OPTIONAL_PIPELINE_BLOCKS.filter((b) => ids.has(b.id))
}

export function getPipelineBlockCatalog(design) {
  const core = [
    { id: 'ingest', label: 'Sources', kind: 'core' },
    { id: 'chunk', label: 'Chunking', kind: 'core' },
    { id: 'retrieve', label: 'Search', kind: 'core' },
    { id: 'generator', label: 'Generator', kind: 'core' },
    { id: 'connect', label: 'Connect', kind: 'core' },
  ]
  const optional = listOptionalBlocksOnCanvas(design).map((b) => ({
    id: b.id,
    label: b.label,
    kind: 'optional',
  }))
  return [...core, ...optional]
}
