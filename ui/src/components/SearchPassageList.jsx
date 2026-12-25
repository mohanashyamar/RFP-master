import PropTypes from 'prop-types'
import { libraryLabelForProject } from '../lib/retrieval-status'

const passageKey = (row, index) =>
  row.chunk_id || `${row.project_id || ''}-${row.source}-${index}`

export const SearchPassageList = ({
  passages,
  libraries,
  showLibrary = false,
  highlightSource = '',
  onSelectPassage = null,
}) => {
  if (!passages?.length) return null
  return (
    <ul className="mt-3 space-y-3 text-sm text-slate-700 max-h-[28rem] overflow-y-auto">
      {passages.map((row, index) => {
        const score = row.rerank_score ?? row.score
        return (
          <li
            key={passageKey(row, index)}
            id={`citation-${index}`}
            data-citation-source={row.source}
            className={`rounded-lg border p-3 ${
              highlightSource && row.source === highlightSource
                ? 'border-indigo-400 bg-indigo-50'
                : 'border-slate-100 bg-slate-50/70'
            }`}
          >
            <div className="flex flex-wrap items-center justify-between gap-2 mb-1">
              {onSelectPassage ? (
                <button
                  type="button"
                  onClick={() => onSelectPassage(row)}
                  className="text-xs font-medium text-indigo-700 hover:underline truncate text-left"
                >
                  {row.source}{row.page != null ? ` · p.${row.page}` : ''}
                </button>
              ) : (
                <span className="text-xs font-medium text-slate-600 truncate">{row.source}</span>
              )}
              {score != null && score !== '' && (
                <span className="text-[11px] font-medium text-indigo-700 bg-indigo-50 px-2 py-0.5 rounded-full">
                  score {Number(score).toFixed(3)}
                </span>
              )}
            </div>
            {showLibrary && row.project_id && (
              <span className="text-xs font-medium text-indigo-700 block mb-1">
                {libraryLabelForProject(row.project_id, libraries)}
              </span>
            )}
            <p className="leading-relaxed text-slate-700">
              {row.document?.slice(0, 420)}
              {row.document?.length > 420 ? '…' : ''}
            </p>
          </li>
        )
      })}
    </ul>
  )
}

SearchPassageList.propTypes = {
  passages: PropTypes.arrayOf(PropTypes.object).isRequired,
  libraries: PropTypes.arrayOf(PropTypes.object),
  showLibrary: PropTypes.bool,
  highlightSource: PropTypes.string,
  onSelectPassage: PropTypes.func,
}
