import { useEffect, useRef, useState } from 'react'
import { Handle, Position } from '@xyflow/react'
import {
  canvasNodePropTypes,
  pluralSuffix,
  renameCardA11yProps,
} from './canvas-node-props'

const ACCENT_COLORS = [
  'bg-indigo-500', 'bg-emerald-500', 'bg-violet-500',
  'bg-amber-500', 'bg-rose-500', 'bg-cyan-500',
]

function colorForId(id = '') {
  let h = 0
  for (let i = 0; i < id.length; i++) {
    const code = id.codePointAt(i) ?? 0
    h = (h * 31 + code) & 0xffff
    if (code > 0xffff) i += 1
  }
  return ACCENT_COLORS[h % ACCENT_COLORS.length]
}

export function DivisionNode({ data, selected }) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState('')
  const inputRef = useRef(null)
  const accent = colorForId(data.id)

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
      <div className={`absolute left-0 top-0 bottom-0 w-1 ${accent}`} />

      <Handle type="target" position={Position.Left} className="!bg-slate-400 !w-3 !h-3 !border-white !border-2 !left-0.5" />
      <Handle type="source" position={Position.Right} className="!bg-slate-400 !w-3 !h-3 !border-white !border-2" />

      <div className="pl-3.5 pr-4 pt-3 pb-2">
        <div className="flex items-center gap-1.5 mb-1">
          <span className="text-sm leading-none text-slate-500">◆</span>
          <span className="text-[10px] font-semibold uppercase tracking-wider text-slate-400">Division</span>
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
            {data.childCount} child{pluralSuffix(data.childCount, 'ren')}
          </p>
        )}
      </div>

      <div className="pl-3.5 pr-3 pb-2.5 flex items-center gap-1.5 justify-between">
        <div className="flex flex-wrap gap-1">
          <button
            type="button"
            className="nodrag text-xs px-2 py-0.5 bg-slate-50 text-slate-600 rounded-lg hover:bg-slate-100 font-medium transition-colors"
            onClick={(e) => { e.stopPropagation(); data.callbacks.onAddChild(data.id, 'team') }}
          >
            + Team
          </button>
          <button
            type="button"
            className="nodrag text-xs px-2 py-0.5 bg-slate-50 text-slate-600 rounded-lg hover:bg-slate-100 font-medium transition-colors"
            onClick={(e) => { e.stopPropagation(); data.callbacks.onAddChild(data.id, 'collection') }}
          >
            + Collection
          </button>
        </div>
        <button
          type="button"
          className="nodrag text-xs px-1.5 py-0.5 text-slate-400 rounded hover:text-red-500 hover:bg-red-50 transition-colors"
          title="Delete division"
          onClick={(e) => { e.stopPropagation(); data.callbacks.onDelete(data.id) }}
        >
          ×
        </button>
      </div>
    </div>
  )
}

DivisionNode.propTypes = canvasNodePropTypes
