import PropTypes from 'prop-types'

export const StudioBreadcrumb = ({ items, onNavigate }) => {
  if (!items?.length) return null
  return (
    <nav className="flex flex-wrap items-center gap-1 text-xs text-slate-600" aria-label="Canvas location">
      {items.map((item, index) => {
        const isLast = index === items.length - 1
        const key = item.id || item.label
        if (isLast) {
          return (
            <span key={key} className="font-medium text-slate-900 truncate max-w-[12rem]">
              {item.label}
            </span>
          )
        }
        return (
          <span key={key} className="flex items-center gap-1">
            <button
              type="button"
              className="text-indigo-600 hover:underline truncate max-w-[10rem]"
              onClick={() => onNavigate?.(item)}
            >
              {item.label}
            </button>
            <span className="text-slate-500">›</span>
          </span>
        )
      })}
    </nav>
  )
}

StudioBreadcrumb.propTypes = {
  items: PropTypes.arrayOf(
    PropTypes.shape({
      id: PropTypes.string,
      label: PropTypes.string.isRequired,
      href: PropTypes.string,
    }),
  ),
  onNavigate: PropTypes.func,
}
