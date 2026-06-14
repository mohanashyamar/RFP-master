import PropTypes from 'prop-types'
import { Handle, Position } from '@xyflow/react'
import { CANVAS_HANDLE_SOURCE, CANVAS_HANDLE_TARGET } from '../../canvas/nodes/canvas-handle-classes'

const BLOCK_COLORS = {
  vector_store: 'border-sky-400 bg-sky-50',
  embedding_default: 'border-violet-400 bg-violet-50',
  rerank_default: 'border-indigo-400 bg-indigo-50',
}

export function PlatformBlockNode({ data, selected }) {
  const colorClass = BLOCK_COLORS[data.blockId] || 'border-slate-300 bg-white'
  const ring = selected || data.selected ? 'ring-2 ring-indigo-500 ring-offset-1' : ''

  return (
    <div className={`rounded-lg border-2 px-3 py-2 min-w-[130px] shadow-sm ${colorClass} ${ring}`}>
      <Handle type="target" position={Position.Left} className={CANVAS_HANDLE_TARGET} />
      <p className="text-xs font-semibold text-slate-900">{data.label}</p>
      {data.summary && (
        <p className="text-[10px] text-slate-600 mt-1 leading-snug truncate max-w-[150px]" title={data.summary}>
          {data.summary}
        </p>
      )}
      <Handle type="source" position={Position.Right} className={CANVAS_HANDLE_SOURCE} />
    </div>
  )
}

PlatformBlockNode.propTypes = {
  data: PropTypes.shape({
    blockId: PropTypes.string,
    label: PropTypes.string,
    summary: PropTypes.string,
    selected: PropTypes.bool,
  }),
  selected: PropTypes.bool,
}
