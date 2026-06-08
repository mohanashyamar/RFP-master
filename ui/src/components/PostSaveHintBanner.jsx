import PropTypes from 'prop-types'
import { POST_SAVE_HINT_COPY } from '../studio/copy'

const postSaveHintToneClass = (hint) => {
  if (hint === 'reindex_required' || hint === 'model_server_reload') {
    return 'bg-amber-50 border-amber-200 text-amber-900'
  }
  return 'bg-emerald-50 border-emerald-200 text-emerald-900'
}

export const PostSaveHintBanner = ({ hint, active }) => {
  if (!hint) return null
  const copy = POST_SAVE_HINT_COPY[hint] || POST_SAVE_HINT_COPY.ready
  return (
    <output className={`block text-sm rounded-lg p-3 border ${postSaveHintToneClass(hint)}`}>
      <p>{copy}</p>
      {active?.embedding?.model_id && (
        <p className="text-xs mt-2 opacity-90">
          Active indexing model: {active.embedding.model_id}
          {active.embedding.inherited ? ' (organization default)' : ' (library override)'}
          {' · '}
          Reranker: {active.reranker?.model_id || '—'}
          {active.reranker?.inherited ? ' (organization default)' : ' (library override)'}
        </p>
      )}
    </output>
  )
}

PostSaveHintBanner.propTypes = {
  hint: PropTypes.string,
  active: PropTypes.shape({
    embedding: PropTypes.shape({
      model_id: PropTypes.string,
      inherited: PropTypes.bool,
    }),
    reranker: PropTypes.shape({
      model_id: PropTypes.string,
      inherited: PropTypes.bool,
    }),
  }),
}
