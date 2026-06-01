import PropTypes from 'prop-types'
import { LIBRARY_BLOCKS } from './library-canvas'

export const PipelineStepStrip = ({ selected, onSelect }) => (
  <nav className="flex flex-wrap gap-2" aria-label="Pipeline steps">
    {LIBRARY_BLOCKS.map((block) => (
      <button
        key={block.id}
        type="button"
        onClick={() => onSelect(block.id)}
        className={`px-3 py-1.5 text-sm rounded-lg border ${
          selected === block.id
            ? 'border-indigo-500 bg-indigo-50 text-indigo-800 font-medium'
            : 'border-slate-200 text-slate-700 hover:bg-slate-50'
        }`}
      >
        {block.label}
      </button>
    ))}
  </nav>
)

PipelineStepStrip.propTypes = {
  selected: PropTypes.string,
  onSelect: PropTypes.func.isRequired,
}
