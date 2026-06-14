import { useCallback, useRef } from 'react'
import { saveCanvasPositions } from '../../../lib/canvas-persistence'
import { STRUCTURE_CANVAS_STORAGE_KEY } from './organization-structure-constants'
import { useCanvasHistory } from './studio/useCanvasHistory'
import {
  captureHierarchySnapshot,
  restoreHierarchySnapshot,
} from './structure-hierarchy-snapshot'

export function useStructureCanvasHistory({
  nodes,
  edges,
  setNodes,
  setEdges,
  savedPositionsRef,
  flatNodes,
  moveNode,
  detachNode,
  invalidateStructure,
}) {
  const flatNodesRef = useRef(flatNodes)
  flatNodesRef.current = flatNodes

  const { takeSnapshot, undo, redo, canUndo, canRedo, clearHistory } = useCanvasHistory()

  const canvasHistoryState = useCallback(
    () => ({
      nodes,
      edges,
      hierarchy: captureHierarchySnapshot(flatNodes),
    }),
    [nodes, edges, flatNodes],
  )

  const applyCanvasHistory = useCallback(
    async (state) => {
      if (!state?.nodes) return
      setNodes(state.nodes)
      if (state.edges) setEdges(state.edges)
      const compact = Object.fromEntries(state.nodes.map((n) => [n.id, n.position]))
      savedPositionsRef.current = compact
      saveCanvasPositions(
        STRUCTURE_CANVAS_STORAGE_KEY,
        Object.entries(compact).map(([id, position]) => ({ id, position })),
      )
      if (state.hierarchy) {
        await restoreHierarchySnapshot({
          target: state.hierarchy,
          currentNodes: flatNodesRef.current,
          moveNode,
          detachNode,
        })
        invalidateStructure?.()
      }
    },
    [setNodes, setEdges, savedPositionsRef, moveNode, detachNode, invalidateStructure],
  )

  const recordHistory = useCallback(() => {
    takeSnapshot(canvasHistoryState())
  }, [takeSnapshot, canvasHistoryState])

  const handleCanvasUndo = useCallback(async () => {
    const previous = undo(canvasHistoryState())
    if (previous) await applyCanvasHistory(previous)
  }, [applyCanvasHistory, undo, canvasHistoryState])

  const handleCanvasRedo = useCallback(async () => {
    const next = redo(canvasHistoryState())
    if (next) await applyCanvasHistory(next)
  }, [applyCanvasHistory, redo, canvasHistoryState])

  return {
    recordHistory,
    clearHistory,
    handleCanvasUndo,
    handleCanvasRedo,
    canUndo,
    canRedo,
  }
}
