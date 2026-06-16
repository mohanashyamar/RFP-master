import { isEditableTarget } from '../../../lib/keyboard-guards'
import { copyPipelineCanvasSelection, pastePipelineCanvasPositions } from './pipeline-canvas-clipboard'

const PIPELINE_MOD_SHORTCUTS = [
  {
    match: (event, mod) => mod && event.key === 's',
    run: (event, actions) => {
      event.preventDefault()
      actions.handleSave()
    },
  },
  {
    match: (event, mod) => mod && event.key === 'z' && !event.shiftKey,
    run: (event, actions) => {
      event.preventDefault()
      actions.handleUndo()
    },
  },
  {
    match: (event, mod) => mod && (event.key === 'y' || (event.key === 'z' && event.shiftKey)),
    run: (event, actions) => {
      event.preventDefault()
      actions.handleRedo()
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
    match: (event, mod) => mod && event.key === 'c',
    run: (event, actions) => {
      const clip = copyPipelineCanvasSelection(actions.nodes)
      if (!clip) return
      event.preventDefault()
      actions.clipboardRef.current = clip
      actions.toast.success('Copied node layout.')
    },
  },
  {
    match: (event, mod) => mod && event.key === 'v',
    run: (event, actions) => {
      if (!actions.clipboardRef.current) return
      event.preventDefault()
      actions.takeSnapshot(actions.historyState())
      pastePipelineCanvasPositions(
        actions.clipboardRef.current,
        actions.nodes,
        actions.setNodes,
      )
    },
  },
  {
    match: (event, mod) => mod && event.shiftKey && event.key.toLowerCase() === 'f',
    run: (event, actions) => {
      event.preventDefault()
      actions.handleFitView()
    },
  },
]

export const handlePipelineCanvasKeyDown = (event, actions) => {
  if (isEditableTarget(event.target)) return
  const mod = event.metaKey || event.ctrlKey
  const shortcut = PIPELINE_MOD_SHORTCUTS.find((entry) => entry.match(event, mod))
  if (shortcut) {
    shortcut.run(event, actions)
    return
  }
  if (event.key === '?' && !mod) {
    event.preventDefault()
    actions.setShortcutsOpen(true)
  }
}
