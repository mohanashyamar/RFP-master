import { useEffect, useRef, useState } from 'react'
import { Handle, Position } from '@xyflow/react'
import {
  canvasNodePropTypes,
  pluralSuffix,
  renameCardA11yProps,
} from './canvas-node-props'

export function OrgNode({ data, selected }) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const inputRef = useRef(null)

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
    if (val && val !== data.display_name) data.callbacks.onRenameOrg(val)
    setEditing(false)
  }

  const cancel = () => setEditing(false)

  return (
    <div
      className={`bg-white rounded-xl border-2 shadow-sm min-w-[230px] transition-shadow ${
        selected ? 'border-indigo-500 shadow-indigo-100 shadow-md' : 'border-slate-300'
      } ${data.isDropTarget ? 'ring-2 ring-emerald-400 ring-offset-2' : ''}`}
      {...renameCardA11yProps(startEdit)}
    >
      <Handle type="target" position={Position.Left} id="db-in" className="!bg-blue-400 !w-3 !h-3 !border-white !border-2" />
      <Handle type="source" position={Position.Right} id="hier-out" className="!bg-slate-400 !w-3 !h-3 !border-white !border-2" />

      <div className="px-4 pt-3 pb-2">
        <div className="flex items-center gap-1.5 mb-1">
          <span className="text-base leading-none">🏢</span>
          <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">Organization</span>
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
          <p
            className="text-sm font-semibold text-slate-900 truncate cursor-text"
            title="Double-click to rename"
          >
            {data.display_name || 'Your Organization'}
          </p>
        )}

        {data.childCount > 0 && (
          <p className="text-xs text-slate-400 mt-0.5">
            {data.childCount} child node{pluralSuffix(data.childCount, 's')}
          </p>
        )}
      </div>

      <div className="px-3 pb-3 flex flex-wrap gap-1.5">
        <button
          type="button"
          className="nodrag text-xs px-2.5 py-1 bg-indigo-50 text-indigo-700 rounded-lg hover:bg-indigo-100 font-medium transition-colors"
          onClick={(e) => { e.stopPropagation(); data.callbacks.onAddChild(data.id, 'division') }}
        >
          + Division
        </button>
        <button
          type="button"
          className="nodrag text-xs px-2.5 py-1 bg-slate-50 text-slate-600 rounded-lg hover:bg-slate-100 font-medium transition-colors"
          onClick={(e) => { e.stopPropagation(); data.callbacks.onAddChild(data.id, 'team') }}
        >
          + Team
        </button>
        <button
          type="button"
          className="nodrag text-xs px-2.5 py-1 bg-slate-50 text-slate-600 rounded-lg hover:bg-slate-100 font-medium transition-colors"
          onClick={(e) => { e.stopPropagation(); data.callbacks.onAddChild(data.id, 'collection') }}
        >
          + Collection
        </button>
      </div>
    </div>
  )
}

OrgNode.propTypes = canvasNodePropTypes
