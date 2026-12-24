import PropTypes from 'prop-types'
import { useMemo, useState } from 'react'
import { writePipelineBlockDragId } from '../../../lib/product-storage-keys'
import { filterPaletteSections } from './pipeline-palette-catalog'

export const PipelineNodePalette = ({
  selectedBlockId,
  onSelectBlock,
  optionalOnCanvas = [],
  readOnly = false,
}) => {
  const [query, setQuery] = useState('')
  const sections = useMemo(() => filterPaletteSections(query), [query])
  const onCanvasSet = new Set(optionalOnCanvas)

  const handleSelect = (entry) => {
    if (entry.kind === 'inspector' && entry.blockId) {
      onSelectBlock(entry.blockId)
      return
    }
    onSelectBlock(entry.id)
  }

  const handleDragStart = (event, entry) => {
    if (readOnly || entry.kind !== 'optional' || onCanvasSet.has(entry.id)) return
    writePipelineBlockDragId(event.dataTransfer, entry.id)
    event.dataTransfer.effectAllowed = 'copy'
  }

  return (
    <div className="space-y-3">
      <input
        type="search"
        value={query}
        onChange={(e) => setQuery(e.target.value)}
        placeholder="Search components…"
        className="w-full text-xs border border-slate-300 rounded-lg px-2 py-1.5 focus:outline-none focus:ring-2 focus:ring-indigo-500"
        aria-label="Search pipeline components"
      />
      {sections.map((section) => (
        <div key={section.id}>
          <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500 px-1 mb-1">
            {section.label}
          </p>
          <ul className="space-y-1">
            {section.blocks.map((entry) => {
              const activeId = entry.kind === 'inspector' ? entry.blockId : entry.id
              const active = selectedBlockId === activeId
              const onCanvas = entry.kind === 'optional' && onCanvasSet.has(entry.id)
              return (
                <li key={`${section.id}-${entry.id}`}>
                  <button
                    type="button"
                    draggable={!readOnly && entry.kind === 'optional' && !onCanvas}
                    onDragStart={(e) => handleDragStart(e, entry)}
                    onClick={() => handleSelect(entry)}
                    className={`w-full text-left text-xs px-2 py-1.5 rounded-lg transition-colors ${
                      active && entry.kind === 'block'
                        ? 'bg-indigo-600 text-white'
                        : 'text-slate-700 hover:bg-white border border-transparent hover:border-slate-200'
                    } ${!readOnly && entry.kind === 'optional' && !onCanvas ? 'cursor-grab active:cursor-grabbing' : ''}`}
                  >
                    <span className="font-medium">{entry.label}</span>
                    {entry.hint && (
                      <span
                        className={`block text-[10px] mt-0.5 ${
                          active && entry.kind === 'block' ? 'text-indigo-100' : 'text-slate-500'
                        }`}
                      >
                        {onCanvas ? 'On canvas' : entry.hint}
                      </span>
                    )}
                  </button>
                </li>
              )
            })}
          </ul>
        </div>
      ))}
      <p className="text-[10px] text-slate-500 px-1">
        {readOnly
          ? 'Pipeline settings are read-only for this account.'
          : 'Drag extensions onto the canvas between connected core blocks.'}
      </p>
    </div>
  )
}

PipelineNodePalette.propTypes = {
  selectedBlockId: PropTypes.string,
  onSelectBlock: PropTypes.func.isRequired,
  optionalOnCanvas: PropTypes.arrayOf(PropTypes.string),
  readOnly: PropTypes.bool,
}
