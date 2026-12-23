import PropTypes from 'prop-types'

export { ConfirmModal } from '../components/ConfirmModal'

export function IngestBm25Notice({ show }) {
  if (!show) return null
  return (
    <output className="block text-sm text-sky-900 bg-sky-50 border border-sky-200 rounded-lg p-3">
      <p className="font-medium">Keyword index (BM25) was not built</p>
      <p className="mt-1 text-sky-800">
        Ingest finished but hybrid keyword ranking may be unavailable. Re-run ingest or restart the API if search quality seems low.
      </p>
    </output>
  )
}

IngestBm25Notice.propTypes = {
  show: PropTypes.bool,
}
