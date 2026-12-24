import PropTypes from 'prop-types'

export const QueryHistoryList = ({ history, onSelect, onClear }) => {
  if (!history.length) return null
  return (
    <div className="flex flex-wrap items-center gap-1.5">
      <span className="text-xs text-slate-500">Recent:</span>
      {history.map((q) => (
        <button
          key={q}
          type="button"
          onClick={() => onSelect(q)}
          className="text-xs max-w-[12rem] truncate px-2 py-0.5 rounded-full bg-slate-100 text-slate-700 hover:bg-indigo-50 hover:text-indigo-800"
          title={q}
        >
          {q}
        </button>
      ))}
      <button
        type="button"
        onClick={onClear}
        className="text-xs text-slate-500 hover:text-slate-600"
      >
        Clear
      </button>
    </div>
  )
}

QueryHistoryList.propTypes = {
  history: PropTypes.arrayOf(PropTypes.string).isRequired,
  onSelect: PropTypes.func.isRequired,
  onClear: PropTypes.func.isRequired,
}
