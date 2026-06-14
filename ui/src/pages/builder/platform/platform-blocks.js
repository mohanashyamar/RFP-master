export const PLATFORM_BLOCKS = [
  { id: 'vector_store', label: 'Search database', x: 80, y: 40 },
  { id: 'embedding_default', label: 'Indexing model', x: 280, y: 40 },
  { id: 'rerank_default', label: 'Reranking model', x: 480, y: 40 },
]

export const PLATFORM_EDGES = [
  { id: 'e-vs-emb', source: 'vector_store', target: 'embedding_default' },
  { id: 'e-emb-rr', source: 'embedding_default', target: 'rerank_default' },
]

export function summarizePlatformBlock(blockId, blocks) {
  const block = blocks?.[blockId] || {}
  if (blockId === 'vector_store') {
    return block.provider || 'chroma'
  }
  if (blockId === 'embedding_default' || blockId === 'rerank_default') {
    return block.model_id || '—'
  }
  return ''
}
