import PropTypes from 'prop-types'
import { Handle, Position } from '@xyflow/react'
import { CANVAS_HANDLE_SOURCE, CANVAS_HANDLE_TARGET } from '../../canvas/nodes/canvas-handle-classes'
import { getBlockPortTypes, PORT_TYPES } from '../pipeline-port-types'

const BLOCK_COLORS = {
  ingest: 'border-amber-400 bg-amber-50',
  enrich: 'border-amber-500 bg-amber-50/80',
  s3_connector: 'border-amber-600 bg-amber-50/70',
  chunk: 'border-indigo-400 bg-indigo-50',
  semantic_chunk: 'border-indigo-500 bg-indigo-50/80',
  retrieve: 'border-violet-400 bg-violet-50',
  multi_hop: 'border-violet-500 bg-violet-50/80',
  query_router: 'border-violet-600 bg-violet-50/70',
  elastic_sparse: 'border-orange-500 bg-orange-50/80',
  generator: 'border-emerald-400 bg-emerald-50',
  connect: 'border-slate-400 bg-slate-50',
}

const handleStyle = (portType) => {
  const color = PORT_TYPES[portType]?.color || '#94a3b8'
  return { background: color, borderColor: color }
}

export function PipelineBlockNode({ data, selected }) {
  const colorClass = BLOCK_COLORS[data.blockId] || 'border-slate-300 bg-white'
  const ring = selected || data.selected ? 'ring-2 ring-indigo-500 ring-offset-1' : ''
  const templateDrop =
    data.templateDropActive && data.blockId === 'generator'
      ? 'ring-2 ring-emerald-500 ring-offset-2 border-dashed border-emerald-500'
      : ''
  const ports = getBlockPortTypes(data.blockId)

  return (
    <div className={`rounded-lg border-2 px-3 py-2 min-w-[120px] shadow-sm ${colorClass} ${ring} ${templateDrop}`}>
      {ports.input && (
        <Handle
          type="target"
          position={Position.Left}
          id={`in-${ports.input}`}
          className={CANVAS_HANDLE_TARGET}
          style={handleStyle(ports.input)}
          title={PORT_TYPES[ports.input]?.label}
        />
      )}
      <p className="text-xs font-semibold text-slate-900">{data.label}</p>
      {data.summary && (
        <p className="text-[10px] text-slate-600 mt-1 leading-snug truncate max-w-[140px]" title={data.summary}>
          {data.summary}
        </p>
      )}
      {data.templateDropActive && data.blockId === 'generator' && (
        <p className="text-[10px] text-emerald-700 mt-1 font-medium">Drop template here</p>
      )}
      {ports.output && (
        <Handle
          type="source"
          position={Position.Right}
          id={`out-${ports.output}`}
          className={CANVAS_HANDLE_SOURCE}
          style={handleStyle(ports.output)}
          title={PORT_TYPES[ports.output]?.label}
        />
      )}
    </div>
  )
}

PipelineBlockNode.propTypes = {
  data: PropTypes.shape({
    blockId: PropTypes.string,
    label: PropTypes.string,
    summary: PropTypes.string,
    selected: PropTypes.bool,
    templateDropActive: PropTypes.bool,
  }),
  selected: PropTypes.bool,
}
