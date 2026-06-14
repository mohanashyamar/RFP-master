import {
  canConnectBlockPorts,
  describeInvalidPortConnection,
  getBlockPortTypes,
  isValidPipelinePortConnection,
  PORT_TYPES,
} from './pipeline-port-types'

export const LIBRARY_BLOCKS = [
  { id: 'ingest', label: 'Sources', x: 40, y: 40 },
  { id: 'chunk', label: 'Chunking', x: 200, y: 40 },
  { id: 'retrieve', label: 'Search', x: 360, y: 40 },
  { id: 'generator', label: 'Generator', x: 520, y: 40 },
  { id: 'connect', label: 'Connect', x: 680, y: 40 },
]

export const LIBRARY_EDGES = [
  { id: 'e1', source: 'ingest', target: 'chunk' },
  { id: 'e2', source: 'chunk', target: 'retrieve' },
  { id: 'e3', source: 'retrieve', target: 'generator' },
  { id: 'e4', source: 'generator', target: 'connect' },
]

export const PIPELINE_BLOCK_ORDER = LIBRARY_BLOCKS.map((b) => b.id)

export const VARIANT_MODES = [
  { id: 'minimal', label: 'Minimal (original query only)' },
  { id: 'smart', label: 'Smart (local expansion)' },
  { id: 'full', label: 'Full (templates + expansion)' },
  { id: 'hyde', label: 'HyDE (LLM hypothetical passage)' },
]

export const RETRIEVAL_MODES = [
  { id: 'hybrid', label: 'Hybrid (dense + BM25 + rerank)' },
  { id: 'vector', label: 'Vector only' },
  { id: 'bm25', label: 'BM25 only' },
]

export function isValidPipelineEdge(source, target, edges = []) {
  return isValidPipelinePortConnection({ source, target }, edges)
}

export function isValidPipelineConnection(connection, edges = []) {
  return isValidPipelinePortConnection(connection, edges)
}

export function getPipelineEdgeError(source, target) {
  if (canConnectBlockPorts(source, target)) return ''
  return describeInvalidPortConnection(source, target)
}

export { getBlockPortTypes, PORT_TYPES }

export function summarizeBlock(blockId, blocks) {
  const block = blocks?.[blockId] || {}
  if (blockId === 'ingest') {
    return String(block.sources || 'upload,folder').replaceAll(',', ' · ')
  }
  if (blockId === 'chunk') {
    const strategy = block.chunker_strategy || 'auto'
    return `${strategy} · ${block.chunk_tokens ?? 512} tokens`
  }
  if (blockId === 'retrieve') {
    const mode = block.mode || (block.hybrid === false ? 'vector' : 'hybrid')
    const hop = block.multi_hop_mode && block.multi_hop_mode !== 'auto' ? ` · hop ${block.multi_hop_mode}` : ''
    return `${mode} · top ${block.top_k ?? 8}${hop}`
  }
  if (blockId === 'generator') {
    return block.enabled ? (block.model || 'LLM configured') : 'Disabled'
  }
  if (blockId === 'connect') {
    return block.mcp ? 'MCP enabled' : 'API'
  }
  if (blockId === 'enrich') {
    return blocks?.ingest?.enrich ? 'Enrichment on' : 'Enrichment'
  }
  if (blockId === 'multi_hop') {
    const mode = blocks?.retrieve?.multi_hop_mode || 'auto'
    return `Multi-hop · ${mode}`
  }
  if (blockId === 'semantic_chunk') {
    return blocks?.chunk?.chunker_strategy || 'semantic'
  }
  if (blockId === 's3_connector') {
    const raw = blocks?.ingest?.sources
    const hasS3 = Array.isArray(raw)
      ? raw.includes('s3')
      : String(raw || '').split(',').map((s) => s.trim()).includes('s3')
    return hasS3 ? 'S3 enabled' : 'S3 source'
  }
  if (blockId === 'query_router') {
    const mode = blocks?.retrieve?.query_routing_mode || 'auto'
    return `Query routing · ${mode}`
  }
  if (blockId === 'elastic_sparse') {
    const providers = blocks?.retrieve?.retrieval_providers
    const enabled = Array.isArray(providers)
      ? providers.includes('elastic-sparse')
      : false
    return enabled ? 'Elasticsearch sparse' : 'Elasticsearch'
  }
  return ''
}
