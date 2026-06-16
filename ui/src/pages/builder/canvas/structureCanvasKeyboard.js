import { isEditableTarget } from '../../../lib/keyboard-guards'

const STRUCTURE_MOD_SHORTCUTS = [
  {
    match: (event, mod) => mod && event.key === 'z' && !event.shiftKey,
    run: (event, actions) => {
      if (!actions.canUndo) return
      event.preventDefault()
      actions.onUndo?.()
    },
  },
  {
    match: (event, mod) => mod && (event.key === 'y' || (event.key === 'z' && event.shiftKey)),
    run: (event, actions) => {
      if (!actions.canRedo) return
      event.preventDefault()
      actions.onRedo?.()
    },
  },
  {
    match: (event, mod) => mod && event.key.toLowerCase() === 'k',
    run: (event, actions) => {
      event.preventDefault()
      actions.setSpotlightOpen(true)
    },
  },
  {
    match: (event, mod) => mod && event.shiftKey && event.key.toLowerCase() === 'f',
    run: (event, actions) => {
      event.preventDefault()
      actions.onFitView?.()
    },
  },
  {
    match: (event, mod) => mod && event.key === 'c',
    run: (event, actions) => {
      if (actions.onCopyLayout?.()) {
        event.preventDefault()
      }
    },
  },
  {
    match: (event, mod) => mod && event.key === 'v',
    run: (event, actions) => {
      if (actions.onPasteLayout?.()) {
        event.preventDefault()
      }
    },
  },
]

export const handleStructureCanvasKeyDown = (event, actions) => {
  if (isEditableTarget(event.target)) return
  const mod = event.metaKey || event.ctrlKey
  const shortcut = STRUCTURE_MOD_SHORTCUTS.find((entry) => entry.match(event, mod))
  if (shortcut) {
    shortcut.run(event, actions)
    return
  }
  if (event.key === '?' && !mod) {
    event.preventDefault()
    actions.setShortcutsOpen(true)
  }
}

export const handleStructureCanvasDeleteKey = (event, actions) => {
  if (event.key !== 'Delete' && event.key !== 'Backspace') return
  if (isEditableTarget(document.activeElement)) return
  if (actions.mutationBusy || actions.structureReadOnlyRef.current) return
  if (actions.selectedEdgeId) {
    event.preventDefault()
    actions.detachEdgeLink(actions.selectedEdgeId)
    return
  }
  const multiIds = (actions.selectedNodeIds || []).filter((id) => {
    const node = actions.nodesById[id]
    return node && node.type !== 'organization'
  })
  if (multiIds.length > 1) {
    event.preventDefault()
    actions.onBulkDelete?.()
    return
  }
  if (!actions.selectedNodeId) return
  const node = actions.nodesById[actions.selectedNodeId]
  if (node && node.type !== 'organization') {
    actions.setDeleteTarget(node)
  }
}
