import PropTypes from 'prop-types'
import { useCallback, useEffect, useMemo, useState } from 'react'

const normalize = (value) => String(value || '').toLowerCase().trim()

export const CanvasSpotlight = ({
  open,
  items,
  onClose,
  onSelect,
  title = 'Search canvas',
  placeholder = 'Search nodes…',
}) => {
  const [query, setQuery] = useState('')
  const [activeIndex, setActiveIndex] = useState(0)

  const filtered = useMemo(() => {
    const q = normalize(query)
    if (!q) return items.slice(0, 12)
    return items
      .filter((item) => normalize(item.label).includes(q) || normalize(item.hint).includes(q))
      .slice(0, 12)
  }, [items, query])

  useEffect(() => {
    if (!open) {
      setQuery('')
      setActiveIndex(0)
    }
  }, [open])

  useEffect(() => {
    setActiveIndex(0)
  }, [query])

  const handleKeyDown = useCallback(
    (event) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose()
        return
      }
      if (event.key === 'ArrowDown') {
        event.preventDefault()
        setActiveIndex((i) => Math.min(i + 1, filtered.length - 1))
        return
      }
      if (event.key === 'ArrowUp') {
        event.preventDefault()
        setActiveIndex((i) => Math.max(i - 1, 0))
        return
      }
      if (event.key === 'Enter' && filtered[activeIndex]) {
        event.preventDefault()
        onSelect(filtered[activeIndex])
        onClose()
      }
    },
    [activeIndex, filtered, onClose, onSelect],
  )

  if (!open) return null

  return (
    <dialog
      open
      className="fixed inset-0 z-50 m-0 max-h-none max-w-none h-full w-full border-0 bg-black/40 p-4 flex items-start justify-center pt-[12vh]"
      aria-label={title}
      onCancel={(event) => {
        event.preventDefault()
        onClose()
      }}
    >
      <div className="bg-white rounded-xl shadow-xl w-full max-w-md overflow-hidden">
        <div className="px-4 py-3 border-b border-slate-200">
          <p className="text-xs font-semibold text-slate-500 uppercase tracking-wide">{title}</p>
          <input
            type="search"
            className="mt-2 w-full border border-slate-300 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-indigo-500"
            placeholder={placeholder}
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            onKeyDown={handleKeyDown}
            autoFocus
          />
        </div>
        <ul className="max-h-64 overflow-y-auto py-1">
          {filtered.length === 0 && (
            <li className="px-4 py-3 text-sm text-slate-500">No matches</li>
          )}
          {filtered.map((item, index) => (
            <li key={item.id}>
              <button
                type="button"
                className={`w-full text-left px-4 py-2 text-sm ${
                  index === activeIndex ? 'bg-indigo-50 text-indigo-900' : 'hover:bg-slate-50 text-slate-800'
                }`}
                onMouseEnter={() => setActiveIndex(index)}
                onClick={() => {
                  onSelect(item)
                  onClose()
                }}
              >
                <span className="font-medium">{item.label}</span>
                {item.hint && (
                  <span className="ml-2 text-xs text-slate-500">{item.hint}</span>
                )}
              </button>
            </li>
          ))}
        </ul>
      </div>
    </dialog>
  )
}

const spotlightItemPropType = PropTypes.shape({
  id: PropTypes.string.isRequired,
  label: PropTypes.string.isRequired,
  hint: PropTypes.string,
})

CanvasSpotlight.propTypes = {
  open: PropTypes.bool,
  items: PropTypes.arrayOf(spotlightItemPropType),
  onClose: PropTypes.func.isRequired,
  onSelect: PropTypes.func.isRequired,
  title: PropTypes.string,
  placeholder: PropTypes.string,
}
