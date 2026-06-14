import { useEffect } from 'react'
import { isEditableTarget } from '../../../lib/keyboard-guards'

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
      if (isEditableTarget(event.target)) return
      const mod = event.metaKey || event.ctrlKey
      if (mod && event.key === 'z' && !event.shiftKey) {
        if (canUndo) {
          event.preventDefault()
          onUndo?.()
        }
        return
      }
      if (mod && (event.key === 'y' || (event.key === 'z' && event.shiftKey))) {
        if (canRedo) {
          event.preventDefault()
          onRedo?.()
        }
        return
      }
      if (mod && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setSpotlightOpen(true)
        return
      }
      if (mod && event.shiftKey && event.key.toLowerCase() === 'f') {
        event.preventDefault()
        onFitView?.()
        return
      }
      if (mod && event.key === 'c') {
        if (onCopyLayout?.()) {
          event.preventDefault()
        }
        return
      }
      if (mod && event.key === 'v') {
        if (onPasteLayout?.()) {
          event.preventDefault()
        }
        return
      }
      if (event.key === '?' && !mod) {
        event.preventDefault()
        setShortcutsOpen(true)
      }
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
    const handler = (e) => {
      if (e.key !== 'Delete' && e.key !== 'Backspace') return
      if (isEditableTarget(document.activeElement)) return
      if (mutationBusy || structureReadOnlyRef.current) return
      if (selectedEdgeId) {
        e.preventDefault()
        detachEdgeLink(selectedEdgeId)
        return
      }
      const multiIds = (selectedNodeIds || []).filter((id) => {
        const n = nodesById[id]
        return n && n.type !== 'organization'
      })
      if (multiIds.length > 1) {
        e.preventDefault()
        onBulkDelete?.()
        return
      }
      if (selectedNodeId) {
        const n = nodesById[selectedNodeId]
        if (n && n.type !== 'organization') setDeleteTarget(n)
      }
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
