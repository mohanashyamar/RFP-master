import PropTypes from 'prop-types'
import { libraryLabelForProject } from '../lib/retrieval-status'

const passageKey = (row, index) =>
  row.chunk_id || `${row.project_id || ''}-${row.source}-${index}`

export const SearchPassageList = ({ passages, libraries, showLibrary = false }) => {
  if (!passages?.length) return null
  return (
    <ul className="mt-3 space-y-2 text-sm text-slate-700 max-h-64 overflow-y-auto">
      {passages.map((row, index) => (
        <li key={passageKey(row, index)} className="border-b border-slate-100 pb-2 last:border-0">
          {showLibrary && row.project_id && (
            <span className="text-xs font-medium text-indigo-700 block mb-0.5">
              {libraryLabelForProject(row.project_id, libraries)}
            </span>
          )}
          <span className="text-xs text-slate-500 block">{row.source}</span>
          {row.document?.slice(0, 280)}
          {row.document?.length > 280 ? '…' : ''}
        </li>
      ))}
    </ul>
  )
}

SearchPassageList.propTypes = {
  passages: PropTypes.arrayOf(PropTypes.object).isRequired,
  libraries: PropTypes.arrayOf(PropTypes.object),
  showLibrary: PropTypes.bool,
}
