import { useEffect, useRef, useState } from 'react'
import { Handle, Position } from '@xyflow/react'
import {
  canvasNodePropTypes,
  pluralSuffix,
  renameCardA11yProps,
} from './canvas-node-props'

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

  return (
    <div
      className={`relative bg-white rounded-xl border shadow-sm min-w-[210px] overflow-hidden transition-shadow ${
        selected ? 'border-indigo-400 shadow-indigo-100 shadow-md' : 'border-slate-200'
      } ${data.isDropTarget ? 'ring-2 ring-emerald-400 ring-offset-2' : ''}`}
      {...renameCardA11yProps(startEdit)}
    >
      <div className={`absolute left-0 top-0 bottom-0 w-1.5 ${barClass}`} />

      <Handle type="target" position={Position.Left} className="!bg-slate-400 !w-3 !h-3 !border-white !border-2 !left-1" />
      <Handle type="source" position={Position.Right} className="!bg-slate-400 !w-3 !h-3 !border-white !border-2" />

      <div className="pl-4 pr-4 pt-3 pb-2">
        <div className="flex items-center gap-1.5 mb-1">
          <span className="text-sm leading-none">📚</span>
          <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">Collection</span>
          {data.status === 'stale' && (
            <span
              className="text-[9px] font-semibold uppercase tracking-wide text-amber-800 bg-amber-100 px-1 rounded"
              title="Chunk metadata may not match structure tags. Run Re-tag on the dashboard."
            >
              stale tags
            </span>
          )}
        </div>

        {editing ? (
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
        )}


        {data.childCount > 0 && (
          <p className="text-xs text-slate-400 mt-0.5">
            {data.childCount} sub-collection{pluralSuffix(data.childCount, 's')}
          </p>
        )}
      </div>

      <div className="pl-4 pr-3 pb-2.5 flex items-center gap-1.5 justify-between">
        <div className="flex flex-wrap gap-1">
          <button
            type="button"
            className="nodrag text-xs px-2 py-0.5 bg-slate-50 text-slate-600 rounded-lg hover:bg-slate-100 font-medium transition-colors"
            onClick={(e) => { e.stopPropagation(); data.callbacks.onAddChild(data.id, 'collection') }}
          >
            + Sub-collection
          </button>
          {data.project_id && (
            <button
              type="button"
              className="nodrag text-xs px-2 py-0.5 bg-indigo-50 text-indigo-700 rounded-lg hover:bg-indigo-100 font-medium transition-colors"
              title="Open file manager"
              onClick={(e) => { e.stopPropagation(); data.callbacks.onOpenLibrary(data.project_id) }}
            >
              Files ↗
            </button>
          )}
        </div>
        <button
          type="button"
          className="nodrag text-xs px-1.5 py-0.5 text-slate-400 rounded hover:text-red-500 hover:bg-red-50 transition-colors"
          title="Delete collection"
          onClick={(e) => { e.stopPropagation(); data.callbacks.onDelete(data.id) }}
        >
          ×
        </button>
      </div>
    </div>
  )
}

CollectionNode.propTypes = canvasNodePropTypes
