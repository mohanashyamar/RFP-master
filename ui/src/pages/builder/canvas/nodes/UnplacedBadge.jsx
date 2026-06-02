import PropTypes from 'prop-types'

export const UnplacedBadge = ({ className = '' }) => (
  <span
    className={`inline-flex items-center text-[10px] font-semibold uppercase tracking-wide text-amber-800 bg-amber-100 border border-amber-300 rounded px-1.5 py-0.5 ${className}`}
  >
    Unplaced
  </span>
)

UnplacedBadge.propTypes = {
  className: PropTypes.string,
}
