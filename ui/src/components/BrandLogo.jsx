import { useId } from 'react'
import PropTypes from 'prop-types'

/** Pixel size for each named preset. `md` matches the 44px auth-card badge. */
export const BRAND_LOGO_SIZES = Object.freeze({ sm: 32, md: 44, lg: 64 })

export const BRAND_LOGO_LABEL = 'Nexus RAG Platform'

// Four knowledge nodes placed on the corners of a letter "N":
// left stem (top-left to bottom-left), diagonal (top-left to bottom-right),
// right stem (top-right to bottom-right). Coordinates are in a 64x64 viewBox.
const NODES = Object.freeze({
  topLeft: [20.5, 18.5],
  bottomLeft: [20.5, 45.5],
  topRight: [43.5, 18.5],
  bottomRight: [43.5, 45.5],
})

const LINKS = Object.freeze([
  { from: 'topLeft', to: 'bottomLeft', stroke: '#E0E7FF', opacity: 0.92 },
  { from: 'topRight', to: 'bottomRight', stroke: '#E0E7FF', opacity: 0.92 },
  { from: 'topLeft', to: 'bottomRight', stroke: '#FFFFFF', opacity: 1 },
])

const resolveSize = (size) => {
  if (typeof size === 'number') {
    return Number.isFinite(size) && size > 0 ? size : BRAND_LOGO_SIZES.md
  }
  return BRAND_LOGO_SIZES[size] ?? BRAND_LOGO_SIZES.md
}

// useId() values contain colons (e.g. ":r1:"), which are unsafe inside url(#...).
const toSafeId = (rawId) => `nexus-${rawId.replace(/[^a-zA-Z0-9_-]/g, '')}`

/**
 * Nexus RAG Platform brand mark: connected knowledge nodes forming an "N"
 * inside an indigo-to-violet rounded-square badge.
 *
 * Decorative by default (hidden from assistive tech) because it is normally
 * paired with the visible product name. Pass `decorative={false}` when the
 * logo stands alone so it is announced as "Nexus RAG Platform".
 */
export const BrandLogo = ({ size = 'md', className, decorative = true }) => {
  const uid = toSafeId(useId())
  const ids = {
    background: `${uid}-bg`,
    sheen: `${uid}-sheen`,
    clip: `${uid}-clip`,
  }
  const px = resolveSize(size)
  const a11yProps = decorative
    ? { 'aria-hidden': 'true' }
    : { role: 'img', 'aria-label': BRAND_LOGO_LABEL }

  return (
    <svg
      xmlns="http://www.w3.org/2000/svg"
      viewBox="0 0 64 64"
      width={px}
      height={px}
      className={className}
      focusable="false"
      data-testid="brand-logo"
      {...a11yProps}
    >
      <defs>
        <linearGradient id={ids.background} x1="0" y1="0" x2="1" y2="1">
          <stop offset="0" stopColor="#4F46E5" />
          <stop offset="0.52" stopColor="#6366F1" />
          <stop offset="1" stopColor="#7C3AED" />
        </linearGradient>
        <linearGradient id={ids.sheen} x1="0" y1="0" x2="0" y2="1">
          <stop offset="0" stopColor="#FFFFFF" stopOpacity="0.22" />
          <stop offset="0.55" stopColor="#FFFFFF" stopOpacity="0" />
        </linearGradient>
        <clipPath id={ids.clip}>
          <rect width="64" height="64" rx="15" />
        </clipPath>
      </defs>

      <rect width="64" height="64" rx="15" fill={`url(#${ids.background})`} />
      <g clipPath={`url(#${ids.clip})`}>
        <rect width="64" height="64" fill={`url(#${ids.sheen})`} />
        <ellipse cx="14" cy="-6" rx="40" ry="22" fill="#FFFFFF" fillOpacity="0.1" />
      </g>
      <rect
        x="0.75"
        y="0.75"
        width="62.5"
        height="62.5"
        rx="14.25"
        fill="none"
        stroke="#FFFFFF"
        strokeOpacity="0.18"
        strokeWidth="1.5"
      />

      <g strokeWidth="5.2" strokeLinecap="round">
        {LINKS.map(({ from, to, stroke, opacity }) => (
          <line
            key={`${from}-${to}`}
            x1={NODES[from][0]}
            y1={NODES[from][1]}
            x2={NODES[to][0]}
            y2={NODES[to][1]}
            stroke={stroke}
            strokeOpacity={opacity}
          />
        ))}
      </g>

      {Object.entries(NODES).map(([name, [cx, cy]]) => (
        <circle key={name} cx={cx} cy={cy} r="6.2" fill="#FFFFFF" />
      ))}
    </svg>
  )
}

BrandLogo.propTypes = {
  size: PropTypes.oneOfType([PropTypes.number, PropTypes.oneOf(['sm', 'md', 'lg'])]),
  className: PropTypes.string,
  decorative: PropTypes.bool,
}

export default BrandLogo
