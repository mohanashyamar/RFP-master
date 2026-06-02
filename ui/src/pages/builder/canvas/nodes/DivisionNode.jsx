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
import { DivisionTypeIcon } from '../canvas-node-icons'
import { CANVAS_HANDLE_SOURCE, CANVAS_HANDLE_TARGET } from './canvas-handle-classes'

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
      leftAccentClass={accent}
      typeLabel="Division"
      typeIcon={<DivisionTypeIcon />}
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
            {data.childCount} child{pluralSuffix(data.childCount, 'ren')}
          </p>
        ) : null
      }
      footer={<NodeAddButtons data={data} className="pl-4 pr-3 pb-2.5 flex flex-wrap gap-1" />}
    />
  )
}

DivisionNode.propTypes = canvasNodePropTypes
