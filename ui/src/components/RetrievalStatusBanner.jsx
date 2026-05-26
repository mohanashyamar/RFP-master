import PropTypes from 'prop-types'
import { getBm25StalePresentation, getRetrievalStatusPresentation } from '../lib/retrieval-status'

export const RetrievalStatusBanner = ({ status, message, bm25Stale = false }) => {
  const statusBlock = getRetrievalStatusPresentation(status, message)
  const bm25Block = bm25Stale ? getBm25StalePresentation() : null
  if (!statusBlock && !bm25Block) return null
  return (
    <div className="space-y-2" role="status">
      {statusBlock && (
        <output className={`block text-sm border rounded-lg p-3 ${statusBlock.className}`}>
          <p className="font-medium">{statusBlock.title}</p>
          <p className="mt-1 text-sm opacity-90">{statusBlock.body}</p>
        </output>
      )}
      {bm25Block && (
        <output className={`block text-sm border rounded-lg p-3 ${bm25Block.className}`}>
          <p className="font-medium">{bm25Block.title}</p>
          <p className="mt-1 text-sm opacity-90">{bm25Block.body}</p>
        </output>
      )}
    </div>
  )
}

RetrievalStatusBanner.propTypes = {
  status: PropTypes.string,
  message: PropTypes.string,
  bm25Stale: PropTypes.bool,
}
