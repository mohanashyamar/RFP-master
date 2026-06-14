import { useEffect, useRef, useState } from 'react'
import { Handle, Position } from '@xyflow/react'
import {
  canvasNodePropTypes,
  pluralSuffix,
  renameCardA11yProps,
} from './canvas-node-props'
import { NodeAddButtons } from './NodeAddButtons'
import { UnplacedBadge } from './UnplacedBadge'
import { CanvasNodeShell } from './CanvasNodeShell'
import { CollectionTypeIcon } from '../canvas-node-icons'
import { CANVAS_HANDLE_SOURCE, CANVAS_HANDLE_TARGET } from './canvas-handle-classes'

const STATUS_BAR = {
  indexed: 'bg-emerald-500',
  stale: 'bg-amber-400',
  indexing: 'bg-blue-500 animate-pulse',
  error: 'bg-red-500',
  empty: 'bg-slate-300',
  default: 'bg-slate-200',
}

function statusBarClass(status) {
  return STATUS_BAR[status] ?? STATUS_BAR.default
}

export function CollectionNode({ data, selected }) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const inputRef = useRef(null)
  const barClass = statusBarClass(data.status)

  useEffect(() => {
    if (editing) {
      inputRef.current?.focus()
      inputRef.current?.select()
    }
  }, [editing])

  const startEdit = (e) => {
    e.stopPropagation()
    setDraft(data.display_name)
    setEditing(true)
  }

  const commit = () => {
    const val = draft.trim()
    if (val && val !== data.display_name) data.callbacks.onRenameNode(data.id, val)
    setEditing(false)
  }

  const cancel = () => setEditing(false)

  const title = editing ? (
    <input
      ref={inputRef}
      className="nodrag nopan w-full text-sm font-semibold text-slate-900 border border-indigo-400 rounded-md px-1.5 py-0.5 outline-none focus:ring-2 focus:ring-indigo-300"
      value={draft}
      maxLength={64}
      onChange={(e) => setDraft(e.target.value)}
      onKeyDown={(e) => {
        if (e.key === 'Enter') commit()
        if (e.key === 'Escape') cancel()
      }}
      onBlur={commit}
      onClick={(e) => e.stopPropagation()}
    />
  ) : (
    <p className="text-sm font-semibold text-slate-900 truncate cursor-text" title="Double-click to rename">
      {data.display_name}
    </p>
  )

  return (
    <CanvasNodeShell
      selected={selected}
      isDropTarget={data.isDropTarget}
      isFloating={data.isFloating}
      statusBarClass={barClass}
      typeLabel="Collection"
      typeIcon={<CollectionTypeIcon />}
      headerExtra={data.isFloating ? <UnplacedBadge className="ml-auto" /> : null}
      renameProps={renameCardA11yProps(startEdit)}
      handles={(
        <>
          <Handle type="target" position={Position.Left} className={CANVAS_HANDLE_TARGET} />
          {data.showSourceHandle !== false && (
            <Handle type="source" position={Position.Right} className={CANVAS_HANDLE_SOURCE} />
          )}
        </>
      )}
      title={title}
      subtitle={
        data.childCount > 0 ? (
          <p className="text-xs text-slate-400 mt-0.5">
            {data.childCount} sub-collection{pluralSuffix(data.childCount, 's')}
          </p>
        ) : null
      }
      footer={(
        <div className="pl-4 pr-3 pb-2.5 flex flex-wrap gap-1 items-center">
          <NodeAddButtons data={data} className="flex flex-wrap gap-1" />
          {data.project_id && (
            <button
              type="button"
              className="nodrag text-xs px-2 py-0.5 bg-indigo-50 text-indigo-700 rounded-lg hover:bg-indigo-100 font-medium transition-colors"
              title="Open file manager"
              onClick={(e) => {
                e.stopPropagation()
                data.callbacks.onOpenLibrary(data.project_id)
              }}
            >
              Files ↗
            </button>
          )}
          {data.project_id && data.callbacks?.onOpenPipeline && (
            <button
              type="button"
              className="nodrag text-xs px-2 py-0.5 bg-violet-50 text-violet-700 rounded-lg hover:bg-violet-100 font-medium transition-colors"
              title="Edit RAG pipeline on canvas"
              onClick={(e) => {
                e.stopPropagation()
                data.callbacks.onOpenPipeline(data.project_id)
              }}
            >
              Pipeline ↗
            </button>
          )}
        </div>
      )}
    />
  )
}

CollectionNode.propTypes = canvasNodePropTypes
