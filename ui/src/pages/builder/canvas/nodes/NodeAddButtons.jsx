import PropTypes from 'prop-types'

export function NodeAddButtons({ data, className = 'px-3 pb-3 flex flex-wrap gap-1.5' }) {
  const options = data.allowedAddOptions || []
  if (!options.length) return null
  return (
    <div className={className}>
      {options.map((opt) => (
        <button
          key={opt.type}
          type="button"
          className="nodrag text-xs px-2.5 py-1 bg-slate-50 text-slate-600 rounded-lg hover:bg-slate-100 font-medium transition-colors"
          onClick={(e) => {
            e.stopPropagation()
            data.callbacks.onAddChild(data.id, opt.type)
          }}
        >
          + {opt.label}
        </button>
      ))}
    </div>
  )
}

NodeAddButtons.propTypes = {
  data: PropTypes.shape({
    id: PropTypes.string,
    allowedAddOptions: PropTypes.arrayOf(
      PropTypes.shape({
        type: PropTypes.string,
        label: PropTypes.string,
      }),
    ),
    callbacks: PropTypes.shape({
      onAddChild: PropTypes.func,
    }),
  }).isRequired,
  className: PropTypes.string,
}
