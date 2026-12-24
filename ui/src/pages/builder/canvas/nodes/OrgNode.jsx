import { useEffect, useRef, useState } from 'react'
import { Handle, Position } from '@xyflow/react'
import {
  canvasNodePropTypes,
  pluralSuffix,
  renameCardA11yProps,
} from './canvas-node-props'
import { NodeAddButtons } from './NodeAddButtons'
import { CanvasNodeShell } from './CanvasNodeShell'
import { OrgTypeIcon } from '../canvas-node-icons'
import { CANVAS_HANDLE_SOURCE } from './canvas-handle-classes'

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

  const title = editing ? (
    <input
      ref={inputRef}
      className="nodrag nopan w-full text-sm font-semibold text-slate-900 border border-indigo-400 rounded-md px-1.5 py-0.5 outline-none focus:ring-2 focus:ring-indigo-600"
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
  )

  return (
    <CanvasNodeShell
      selected={selected}
      isDropTarget={data.isDropTarget}
      isFloating={false}
      rootNode
      typeLabel="Organization"
      typeIcon={<OrgTypeIcon />}
      renameProps={renameCardA11yProps(startEdit)}
      minWidth="min-w-[230px]"
      handles={
        (data.showSourceHandle ?? true) ? (
          <Handle type="source" position={Position.Right} id="hier-out" className={CANVAS_HANDLE_SOURCE} />
        ) : null
      }
      title={title}
      subtitle={
        data.childCount > 0 ? (
          <p className="text-xs text-slate-500 mt-0.5">
            {data.childCount} child node{pluralSuffix(data.childCount, 's')}
          </p>
        ) : null
      }
      footer={<NodeAddButtons data={data} />}
    />
  )
}

OrgNode.propTypes = canvasNodePropTypes
