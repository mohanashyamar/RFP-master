/** Typed ports for the fixed library pipeline blocks (LangFlow-style compatibility). */

export const PORT_TYPES = {
  files: { color: '#f59e0b', label: 'Files' },
  chunks: { color: '#6366f1', label: 'Chunks' },
  candidates: { color: '#8b5cf6', label: 'Candidates' },
  answer: { color: '#ef4444', label: 'Answer' },
}

export const BLOCK_PORTS = {
  ingest: { input: null, output: 'files' },
  enrich: { input: 'files', output: 'files' },
  s3_connector: { input: 'files', output: 'files' },
  chunk: { input: 'files', output: 'chunks' },
  semantic_chunk: { input: 'files', output: 'chunks' },
  retrieve: { input: 'chunks', output: 'candidates' },
  multi_hop: { input: 'chunks', output: 'chunks' },
  query_router: { input: 'chunks', output: 'chunks' },
  elastic_sparse: { input: 'chunks', output: 'chunks' },
  generator: { input: 'candidates', output: 'answer' },
  connect: { input: 'answer', output: null },
}

export function getBlockPortTypes(blockId) {
  return BLOCK_PORTS[blockId] || { input: null, output: null }
}

export function canConnectBlockPorts(sourceId, targetId) {
  const sourcePorts = getBlockPortTypes(sourceId)
  const targetPorts = getBlockPortTypes(targetId)
  if (!sourcePorts.output || !targetPorts.input) return false
  return sourcePorts.output === targetPorts.input
}

export function describeInvalidPortConnection(sourceId, targetId) {
  const sourcePorts = getBlockPortTypes(sourceId)
  const targetPorts = getBlockPortTypes(targetId)
  if (!sourcePorts.output) {
    return `${sourceId} has no output port.`
  }
  if (!targetPorts.input) {
    return `${targetId} has no input port.`
  }
  const outLabel = PORT_TYPES[sourcePorts.output]?.label || sourcePorts.output
  const inLabel = PORT_TYPES[targetPorts.input]?.label || targetPorts.input
  return `Cannot connect ${outLabel} → ${inLabel}. Expected ${inLabel} from ${outLabel}.`
}

export function isValidPipelinePortConnection(connection, edges = []) {
  const source = connection?.source
  const target = connection?.target
  if (!source || !target || source === target) return false
  if (!canConnectBlockPorts(source, target)) return false
  if (edges.some((e) => e.source === source && e.target === target)) return false
  return true
}
