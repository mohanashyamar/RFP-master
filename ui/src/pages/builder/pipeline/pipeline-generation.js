import { LIBRARY_EDGES } from './pipeline-blocks'

const DEFAULT_PIPELINE_BLOCKS = ['ingest', 'chunk', 'retrieve', 'generator', 'connect']

const edgesFromDesign = (design) => {
  const canvasEdges = design?.canvas?.edges
  if (!canvasEdges?.length) {
    return LIBRARY_EDGES.map((e) => ({ source: e.source, target: e.target }))
  }
  return canvasEdges.map((e) => ({ source: e.source, target: e.target }))
}

export const resolveActivePipelineBlocks = (design) => {
  const edges = edgesFromDesign(design)
  const nodes = new Set(DEFAULT_PIPELINE_BLOCKS)
  edges.forEach((e) => {
    nodes.add(e.source)
    nodes.add(e.target)
  })
  if (!nodes.has('ingest')) {
    return [...DEFAULT_PIPELINE_BLOCKS]
  }
  const active = new Set()
  const queue = ['ingest']
  while (queue.length) {
    const node = queue.shift()
    if (active.has(node)) continue
    active.add(node)
    edges.forEach((e) => {
      if (e.source === node) queue.push(e.target)
    })
  }
  return [...active]
}

export const generatorOnPipelinePath = (design) =>
  resolveActivePipelineBlocks(design).includes('generator')

export const generationIntentEnabled = (design) =>
  Boolean(design?.blocks?.generator?.enabled)

/** Canonical rule — must match kernel `resolve_generation_enabled`. */
export const resolveGenerationEnabled = (design) =>
  generationIntentEnabled(design) && generatorOnPipelinePath(design)
