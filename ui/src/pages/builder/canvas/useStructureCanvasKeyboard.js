import { useEffect } from 'react'
import {
  handleStructureCanvasDeleteKey,
  handleStructureCanvasKeyDown,
} from './structureCanvasKeyboard'

export function useStructureCanvasKeyboard({
  mutationBusy,
  structureReadOnlyRef,
  selectedEdgeId,
  selectedNodeId,
  selectedNodeIds,
  nodesById,
  detachEdgeLink,
  setDeleteTarget,
  onBulkDelete,
  onCopyLayout,
  onPasteLayout,
  onFitView,
  setSpotlightOpen,
  setShortcutsOpen,
  onUndo,
  onRedo,
  canUndo,
  canRedo,
}) {
  useEffect(() => {
    const onKeyDown = (event) => {
      handleStructureCanvasKeyDown(event, {
        canUndo,
        canRedo,
        onUndo,
        onRedo,
        setSpotlightOpen,
        setShortcutsOpen,
        onFitView,
        onCopyLayout,
        onPasteLayout,
      })
    }
    globalThis.addEventListener('keydown', onKeyDown)
    return () => globalThis.removeEventListener('keydown', onKeyDown)
  }, [
    setSpotlightOpen,
    setShortcutsOpen,
    onUndo,
    onRedo,
    canUndo,
    canRedo,
    onFitView,
    onCopyLayout,
    onPasteLayout,
  ])

  useEffect(() => {
    const handler = (event) => {
      handleStructureCanvasDeleteKey(event, {
        mutationBusy,
        structureReadOnlyRef,
        selectedEdgeId,
        selectedNodeIds,
        selectedNodeId,
        nodesById,
        detachEdgeLink,
        setDeleteTarget,
        onBulkDelete,
      })
    }
    globalThis.addEventListener('keydown', handler)
    return () => globalThis.removeEventListener('keydown', handler)
  }, [
    selectedNodeId,
    selectedNodeIds,
    selectedEdgeId,
    nodesById,
    mutationBusy,
    detachEdgeLink,
    setDeleteTarget,
    onBulkDelete,
    structureReadOnlyRef,
  ])
}
