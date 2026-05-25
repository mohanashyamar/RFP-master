/** Highlight ingest log lines surfaced in Studio and bench. */
import PropTypes from 'prop-types'

export const classifyIngestLogLine = (line) => {
  if (!line) return null
  if (/Incremental summary:/i.test(line)) return 'incremental'
  if (/Quarantined \d+ chunk/i.test(line)) return 'quarantine'
  return null
}

export const IngestLogLine = ({ line }) => {
  const kind = classifyIngestLogLine(line)
  if (kind === 'incremental') {
    return <span className="text-emerald-300 font-medium">{line}</span>
  }
  if (kind === 'quarantine') {
    return <span className="text-amber-300 font-medium">{line}</span>
  }
  return <span>{line}</span>
}

IngestLogLine.propTypes = {
  line: PropTypes.string,
}
