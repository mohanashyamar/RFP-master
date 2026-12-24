import PropTypes from 'prop-types'
import { Badge } from './ui/badge'
import { cn } from '../lib/utils'

export const normalizeSources = (sources) => {
  if (!sources) return []
  if (!Array.isArray(sources)) return []
  return sources
    .map((item) => {
      if (typeof item === 'string') return item.trim()
      if (item && typeof item === 'object') {
        return String(item.source || item.filename || item.name || '').trim()
      }
      return ''
    })
    .filter(Boolean)
}

export const sourcesFromResults = (results) => {
  if (!Array.isArray(results)) return []
  const seen = new Set()
  for (const row of results) {
    const src = row?.source ?? row?.metadata?.source
    if (src) seen.add(String(src).trim())
  }
  return [...seen]
}

export const resolveAnswerSources = (sources, results) => {
  const direct = normalizeSources(sources)
  if (direct.length) return direct
  return sourcesFromResults(results)
}

export const AnswerSources = ({ sources, results, className, tone = 'default', onOpen }) => {
  const items = resolveAnswerSources(sources, results)
  if (!items.length) return null
  const labelClass =
    tone === 'indigo' ? 'text-xs font-medium text-indigo-700' : 'text-xs font-medium text-slate-500'
  return (
    <div className={cn('space-y-1.5 pt-1', className)}>
      <p className={labelClass}>Sources</p>
      <ul
        className="flex flex-wrap gap-1.5 list-none p-0 m-0"
        aria-label="Cited sources"
      >
        {items.map((name) => (
          <li key={name}>
            {onOpen ? (
              <button
                type="button"
                onClick={() => onOpen(name)}
                className="max-w-[240px] truncate rounded-full bg-white px-2.5 py-0.5 text-xs font-medium text-indigo-800 ring-1 ring-indigo-200 hover:bg-indigo-50"
                title={`Open citation ${name}`}
                aria-label={`Open citation ${name}`}
              >
                {name}
              </button>
            ) : (
              <Badge
                variant="secondary"
                className="max-w-[240px] truncate"
                title={name}
              >
                {name}
              </Badge>
            )}
          </li>
        ))}
      </ul>
    </div>
  )
}

AnswerSources.propTypes = {
  sources: PropTypes.oneOfType([
    PropTypes.arrayOf(PropTypes.oneOfType([PropTypes.string, PropTypes.object])),
    PropTypes.string,
  ]),
  results: PropTypes.arrayOf(PropTypes.object),
  className: PropTypes.string,
  tone: PropTypes.oneOf(['default', 'indigo']),
  onOpen: PropTypes.func,
}
