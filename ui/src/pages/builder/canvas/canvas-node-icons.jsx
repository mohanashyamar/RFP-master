import PropTypes from 'prop-types'

const typeIconPropTypes = {
  className: PropTypes.string,
}

/** Inline SVG icons for structure canvas nodes (no extra icon dependency). */

export const OrgTypeIcon = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 16 16" fill="none" aria-hidden>
    <path
      d="M2 14V6l6-3 6 3v8H2z"
      stroke="currentColor"
      strokeWidth="1.25"
      strokeLinejoin="round"
    />
    <path d="M6 14V9h4v5" stroke="currentColor" strokeWidth="1.25" />
  </svg>
)
OrgTypeIcon.propTypes = typeIconPropTypes

export const DivisionTypeIcon = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 16 16" fill="none" aria-hidden>
    <path d="M3 4h10M3 8h7M3 12h10" stroke="currentColor" strokeWidth="1.25" strokeLinecap="round" />
  </svg>
)
DivisionTypeIcon.propTypes = typeIconPropTypes

export const TeamTypeIcon = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 16 16" fill="none" aria-hidden>
    <circle cx="5.5" cy="5" r="2" stroke="currentColor" strokeWidth="1.1" />
    <circle cx="10.5" cy="5" r="2" stroke="currentColor" strokeWidth="1.1" />
    <path
      d="M2 13c0-2.2 1.6-3.5 3.5-3.5S9 10.8 9 13M7 13c0-2.2 1.6-3.5 3.5-3.5S14 10.8 14 13"
      stroke="currentColor"
      strokeWidth="1.1"
      strokeLinecap="round"
    />
  </svg>
)
TeamTypeIcon.propTypes = typeIconPropTypes

export const CollectionTypeIcon = ({ className = 'w-4 h-4' }) => (
  <svg className={className} viewBox="0 0 16 16" fill="none" aria-hidden>
    <path
      d="M3 4.5 8 2l5 2.5v7L8 14l-5-2.5v-7z"
      stroke="currentColor"
      strokeWidth="1.15"
      strokeLinejoin="round"
    />
    <path d="M8 2v12M3 4.5l5 2.5 5-2.5" stroke="currentColor" strokeWidth="1.15" />
  </svg>
)
CollectionTypeIcon.propTypes = typeIconPropTypes
