import { buildPipelineNodes } from './pipeline/pipeline-canvas-model'

export {
  LIBRARY_BLOCKS,
  LIBRARY_EDGES,
} from './pipeline/pipeline-blocks'

export const libraryNodeStyle = (blockId, selected) => ({
  border: selected === blockId ? '2px solid #4f46e5' : '1px solid #cbd5e1',
  borderRadius: 8,
  padding: 10,
  fontSize: 12,
  background: '#fff',
  minWidth: 100,
})

export const nodesFromLibraryDesign = (design, selectedBlock, projectId) =>
  buildPipelineNodes(design, selectedBlock, projectId)
