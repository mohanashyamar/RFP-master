import PropTypes from 'prop-types'
import { PLATFORM_BLOCKS } from './platform-blocks'

export function PlatformBlockPalette({ selectedBlockId, onSelectBlock }) {
  return (
    <div className="space-y-1">
      <p className="text-[10px] font-semibold text-slate-500 uppercase tracking-wide px-1 mb-2">
        Platform blocks
      </p>
      {PLATFORM_BLOCKS.map((block) => (
        <button
          key={block.id}
          type="button"
          onClick={() => onSelectBlock(block.id)}
          className={`w-full text-left px-2 py-1.5 text-xs rounded-md border transition-colors ${
            selectedBlockId === block.id
              ? 'border-indigo-400 bg-indigo-50 text-indigo-800'
              : 'border-transparent hover:bg-slate-100 text-slate-700'
          }`}
        >
          {block.label}
        </button>
      ))}
      <p className="text-[10px] text-slate-500 px-1 mt-3 leading-snug">
        Defaults apply to all libraries unless overridden on a library pipeline.
      </p>
    </div>
  )
}

PlatformBlockPalette.propTypes = {
  selectedBlockId: PropTypes.string,
  onSelectBlock: PropTypes.func.isRequired,
}
