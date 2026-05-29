import PropTypes from 'prop-types'
import { Link } from 'react-router-dom'

export const Breadcrumbs = ({ items }) => {
  if (!items?.length) return null
  return (
    <nav aria-label="Breadcrumb" className="text-sm text-slate-600 mb-4">
      <ol className="flex flex-wrap items-center gap-1">
        {items.map((item, index) => {
          const isLast = index === items.length - 1
          const key = `${item.label}-${index}`
          return (
            <li key={key} className="flex items-center gap-1">
              {index > 0 && <span className="text-slate-300" aria-hidden>/</span>}
              {item.to && !isLast ? (
                <Link to={item.to} className="text-indigo-600 hover:text-indigo-800 hover:underline">
                  {item.label}
                </Link>
              ) : (
                <span className={isLast ? 'text-slate-800 font-medium' : ''} aria-current={isLast ? 'page' : undefined}>
                  {item.label}
                </span>
              )}
            </li>
          )
        })}
      </ol>
    </nav>
  )
}

Breadcrumbs.propTypes = {
  items: PropTypes.arrayOf(
    PropTypes.shape({
      label: PropTypes.string.isRequired,
      to: PropTypes.string,
    }),
  ).isRequired,
}
