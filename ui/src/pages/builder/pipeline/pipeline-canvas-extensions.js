import { getOptionalBlockDef, OPTIONAL_BLOCK_IDS, resolveOptionalActivationPatch } from './pipeline-extension-blocks'
import { canConnectBlockPorts } from './pipeline-port-types'

export function edgeId(source, target) {
  return `e-${source}-${target}`
}

export function findEdge(edges, source, target) {
  return edges.find((e) => e.source === source && e.target === target)
}

export function removeEdgeBetween(edges, source, target) {
  return edges.filter((e) => e.source !== source || e.target !== target)
}

export function addOptionalBlockToGraph({ blockId, nodes, edges, rfPosition, blocks }) {
  const def = getOptionalBlockDef(blockId)
  if (!def || nodes.some((n) => n.id === blockId)) {
    return { nodes, edges, blockPatches: null, error: 'Block already on canvas or unknown.' }
  }

  const { splice } = def
  const bridge = findEdge(edges, splice.from, splice.to)
  if (!bridge && splice.skip) {
    const alt = findEdge(edges, splice.from, splice.skip)
    if (!alt) {
      return {
        nodes,
        edges,
        blockPatches: null,
        error: `Connect ${splice.from} to ${splice.skip || splice.to} before adding this block.`,
      }
    }
  } else if (!bridge && !splice.skip) {
    return {
      nodes,
      edges,
      blockPatches: null,
      error: `Draw ${splice.from} → ${splice.to} before adding ${def.label}.`,
    }
  }

  let nextEdges = [...edges]
  if (splice.skip) {
    nextEdges = removeEdgeBetween(nextEdges, splice.from, splice.skip)
    nextEdges = removeEdgeBetween(nextEdges, splice.skip, splice.to)
    nextEdges = [
      ...nextEdges,
      { id: edgeId(splice.from, blockId), source: splice.from, target: blockId },
      { id: edgeId(blockId, splice.to), source: blockId, target: splice.to },
    ]
  } else {
    nextEdges = removeEdgeBetween(nextEdges, splice.from, splice.to)
    nextEdges = [
      ...nextEdges,
      { id: edgeId(splice.from, blockId), source: splice.from, target: blockId },
      { id: edgeId(blockId, splice.to), source: blockId, target: splice.to },
    ]
  }

  if (!canConnectBlockPorts(splice.from, blockId) || !canConnectBlockPorts(blockId, splice.to)) {
    return {
      nodes,
      edges,
      blockPatches: null,
      error: 'Port types do not allow this extension on the current path.',
    }
  }

  const position = rfPosition || def.defaultPosition
  const nextNodes = [
    ...nodes,
    {
      id: blockId,
      type: 'pipelineBlock',
      position,
      data: {
        blockId,
        label: def.label,
        summary: '',
        optional: true,
      },
    },
  ]

  const activation = resolveOptionalActivationPatch(def, blocks)
  const blockPatches = activation
    ? { [activation.block]: activation.patch }
    : null

  return { nodes: nextNodes, edges: nextEdges, blockPatches, error: null }
}

export function removeOptionalBlockFromGraph({ blockId, nodes, edges }) {
  const def = getOptionalBlockDef(blockId)
  if (!def) return { nodes, edges }
  const { splice } = def
  let nextEdges = edges.filter((e) => e.source !== blockId && e.target !== blockId)
  if (splice.skip) {
    nextEdges = [
      ...nextEdges,
      { id: edgeId(splice.from, splice.skip), source: splice.from, target: splice.skip },
      { id: edgeId(splice.skip, splice.to), source: splice.skip, target: splice.to },
    ]
  } else {
    nextEdges = [
      ...nextEdges,
      { id: edgeId(splice.from, splice.to), source: splice.from, target: splice.to },
    ]
  }
  const nextNodes = nodes.filter((n) => n.id !== blockId)
  return { nodes: nextNodes, edges: nextEdges }
}

export function isOptionalPipelineBlock(blockId) {
  return OPTIONAL_BLOCK_IDS.includes(blockId)
}
