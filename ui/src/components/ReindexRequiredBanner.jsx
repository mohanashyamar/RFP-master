import PropTypes from 'prop-types'

export const ReindexRequiredBanner = ({ visible, onDismiss }) => {
  if (!visible) return null
  return (
    <div
      className="text-sm border border-amber-300 bg-amber-50 text-amber-950 rounded-lg p-3"
      role="status"
    >
      <p className="font-medium">Re-index recommended</p>
      <p className="mt-1 text-amber-900">
        Ingest settings changed since the last index build. Run Index now or Rebuild from scratch
        so search uses the updated chunking and embedding configuration.
      </p>
      {onDismiss && (
        <button
          type="button"
          onClick={onDismiss}
          className="mt-2 text-xs underline text-amber-900"
        >
          Dismiss until next save
        </button>
      )}
    </div>
  )
}

ReindexRequiredBanner.propTypes = {
  visible: PropTypes.bool.isRequired,
  onDismiss: PropTypes.func,
}
