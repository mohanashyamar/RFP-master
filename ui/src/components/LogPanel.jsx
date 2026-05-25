import { useState, useEffect, useRef, useCallback } from 'react'
import PropTypes from 'prop-types'

// ── Constants ──────────────────────────────────────────────────────────────────
const MAX_ENTRIES  = 500
const FILTERS      = ['ALL', 'ERROR', 'WARN', 'INFO', 'DEBUG']

const LEVEL_TEXT = {
  ERROR:   'text-red-400',
  WARNING: 'text-yellow-400',
  INFO:    'text-slate-200',
  DEBUG:   'text-slate-500',
}

const LEVEL_ROW_BG = {
  ERROR:   'bg-red-950/40',
  WARNING: 'bg-yellow-950/20',
}

const SOURCE_BADGE = {
  API: 'text-blue-400   bg-blue-900/50',
  UI:  'text-emerald-400 bg-emerald-900/50',
}

// ── Single log line ────────────────────────────────────────────────────────────
function LogLine({ entry }) {
  const levelColor = LEVEL_TEXT[entry.level]  ?? 'text-slate-300'
  const rowBg      = LEVEL_ROW_BG[entry.level] ?? ''
  const badge      = SOURCE_BADGE[entry.source] ?? 'text-slate-400 bg-slate-800'
  const levelLabel = (entry.level ?? 'INFO').slice(0, 4)

  return (
    <div className={`flex items-start gap-1.5 px-2 py-0.5 rounded text-xs font-mono leading-relaxed ${rowBg}`}>
      <span className="text-slate-600 flex-shrink-0 select-none">{entry.time}</span>
      <span className={`flex-shrink-0 px-1 rounded text-[10px] font-medium ${badge}`}>
        {entry.source}
      </span>
      <span className={`flex-shrink-0 w-9 font-semibold ${levelColor}`}>
        {levelLabel}
      </span>
      {entry.project_id && (
        <span className="flex-shrink-0 px-1 rounded text-[10px] text-indigo-300 bg-indigo-950/60 max-w-[72px] truncate" title={entry.project_id}>
          {entry.project_id}
        </span>
      )}
      {entry.phase && (
        <span className="flex-shrink-0 text-slate-600 text-[10px]">{entry.phase}</span>
      )}
      {entry.module && entry.source === 'API' && (
        <span className="flex-shrink-0 text-slate-600 max-w-[80px] truncate">{entry.module}</span>
      )}
      {entry.request_id && (
        <span
          className="flex-shrink-0 text-[10px] text-slate-600 font-mono"
          title={`Request ID: ${entry.request_id}`}
        >
          #{entry.request_id}
        </span>
      )}
      <span className={`break-all ${levelColor}`}>{entry.message}</span>
    </div>
  )
}

function matchesLogEntry(entry, filters) {
  const { filter, projectFilter, phaseFilter, needle, requestNeedle } = filters
  if (requestNeedle && entry.request_id !== requestNeedle) return false
  if (projectFilter !== 'ALL' && entry.project_id !== projectFilter) return false
  if (phaseFilter !== 'ALL' && entry.phase !== phaseFilter) return false
  if (needle && !String(entry.message || '').toLowerCase().includes(needle)) return false
  if (filter === 'ALL') return true
  if (filter === 'WARN') return entry.level === 'WARNING'
  return entry.level === filter
}

// ── Main component ─────────────────────────────────────────────────────────────
export default function LogPanel() {
  const [open,       setOpen]       = useState(() => localStorage.getItem('logpanel') === 'open')
  const [logs,       setLogs]       = useState([])
  const [filter,     setFilter]     = useState('ALL')
  const [connected,  setConnected]  = useState(false)
  const [autoScroll, setAutoScroll] = useState(true)
  const [paused,     setPaused]     = useState(false)
  const [projectFilter, setProjectFilter] = useState('ALL')
  const [phaseFilter, setPhaseFilter] = useState('ALL')
  const [textFilter, setTextFilter] = useState('')
  const [requestFilter, setRequestFilter] = useState('')

  const listRef   = useRef(null)
  const pausedRef = useRef(false)
  const esRef     = useRef(null)

  // ── Sync paused ref ──────────────────────────────────────────────────────────
  useEffect(() => { pausedRef.current = paused }, [paused])

  // ── Persist open / closed ────────────────────────────────────────────────────
  useEffect(() => {
    localStorage.setItem('logpanel', open ? 'open' : 'closed')
  }, [open])

  // ── Add entry ────────────────────────────────────────────────────────────────
  const addEntry = useCallback((entry) => {
    if (pausedRef.current) return
    setLogs(prev => {
      const next = [...prev, entry]
      return next.length > MAX_ENTRIES ? next.slice(-MAX_ENTRIES) : next
    })
  }, [])

  // ── SSE: backend logs ────────────────────────────────────────────────────────
  useEffect(() => {
    let es
    let retryTimer

    const connect = () => {
      es = new EventSource('/api/logs/stream')
      esRef.current = es

      es.onopen = () => setConnected(true)

      es.onmessage = (e) => {
        try {
          addEntry({ ...JSON.parse(e.data), source: 'API' })
        } catch { /* malformed event — ignore */ }
      }

      es.onerror = () => {
        setConnected(false)
        es.close()
        // EventSource would normally auto-reconnect, but Chrome throttles
        // reconnects on error; do it ourselves after a brief delay.
        retryTimer = setTimeout(connect, 3000)
      }
    }

    connect()
    return () => {
      clearTimeout(retryTimer)
      es?.close()
    }
  }, [addEntry])

  // ── Console intercept: frontend logs ────────────────────────────────────────
  useEffect(() => {
    const orig = { error: console.error, warn: console.warn }
    const ts   = () => new Date().toTimeString().slice(0, 8)
    const fmt  = (args) => args
      .map(a => (a instanceof Error ? a.message : typeof a === 'object' ? JSON.stringify(a) : String(a)))
      .join(' ')

    console.error = (...args) => {
      orig.error(...args)
      addEntry({ time: ts(), level: 'ERROR', module: '', message: fmt(args), source: 'UI' })
    }
    console.warn = (...args) => {
      orig.warn(...args)
      addEntry({ time: ts(), level: 'WARNING', module: '', message: fmt(args), source: 'UI' })
    }

    return () => {
      console.error = orig.error
      console.warn  = orig.warn
    }
  }, [addEntry])

  // ── Auto-scroll ──────────────────────────────────────────────────────────────
  useEffect(() => {
    if (!autoScroll || !listRef.current) return
    listRef.current.scrollTop = listRef.current.scrollHeight
  }, [logs, autoScroll])

  // ── Filtered view ────────────────────────────────────────────────────────────
  const projectIds = [...new Set(logs.map(e => e.project_id).filter(Boolean))]
  const phaseIds = [...new Set(logs.map(e => e.phase).filter(Boolean))]

  const needle = textFilter.trim().toLowerCase()

  const requestNeedle = requestFilter.trim()

  const filterState = { filter, projectFilter, phaseFilter, needle, requestNeedle }
  const filtered = logs.filter((e) => matchesLogEntry(e, filterState))

  const handleDownload = () => {
    const lines = filtered.map((e) => {
      const parts = [e.time, e.source, e.level, e.project_id, e.phase, e.message].filter(Boolean)
      return parts.join('\t')
    })
    const blob = new Blob([lines.join('\n')], { type: 'text/plain' })
    const url = URL.createObjectURL(blob)
    const anchor = document.createElement('a')
    anchor.href = url
    anchor.download = `rag-studio-logs-${Date.now()}.txt`
    document.body.appendChild(anchor)
    anchor.click()
    anchor.remove()
    URL.revokeObjectURL(url)
  }

  // ── Count badges per level ───────────────────────────────────────────────────
  const counts = logs.reduce((acc, e) => {
    const k = e.level === 'WARNING' ? 'WARN' : e.level
    acc[k] = (acc[k] ?? 0) + 1
    return acc
  }, {})

  // ── Render ───────────────────────────────────────────────────────────────────
  return (
    <div
      className="fixed top-0 right-0 h-screen z-50 flex transition-transform duration-300 ease-in-out"
      style={{ transform: open ? 'translateX(0)' : 'translateX(calc(100% - 2rem))' }}
    >
      {/* ── Toggle tab ────────────────────────────────────────────────────────── */}
      <button
        onClick={() => setOpen(v => !v)}
        title={open ? 'Hide log panel' : 'Show log panel'}
        className="w-8 self-center flex-shrink-0 bg-slate-800 hover:bg-slate-700
                   text-slate-300 py-10 rounded-l-lg shadow-xl
                   flex flex-col items-center justify-center gap-2
                   border-y border-l border-slate-600 transition-colors"
      >
        {/* Connection indicator */}
        <span className={`w-2 h-2 rounded-full flex-shrink-0 ${
          connected ? 'bg-green-400 shadow-[0_0_4px_#4ade80]' : 'bg-red-500'
        }`} />
        {/* Label */}
        <span
          className="text-[10px] font-semibold tracking-widest uppercase"
          style={{ writingMode: 'vertical-rl', textOrientation: 'mixed' }}
        >
          {open ? '▶ hide' : 'logs ◀'}
        </span>
        {/* Error count badge */}
        {(counts.ERROR ?? 0) > 0 && (
          <span className="text-[10px] font-bold text-red-400 tabular-nums">
            {counts.ERROR > 99 ? '99+' : counts.ERROR}
          </span>
        )}
      </button>

      {/* ── Panel body ────────────────────────────────────────────────────────── */}
      <div className="w-[420px] h-full bg-slate-950 border-l border-slate-700
                      flex flex-col shadow-2xl overflow-hidden">

        {/* Header */}
        <div className="flex items-center justify-between px-3 py-2 border-b border-slate-800 flex-shrink-0 bg-slate-900">
          <div className="flex items-center gap-2">
            <span className={`w-2 h-2 rounded-full flex-shrink-0 ${
              connected ? 'bg-green-400 animate-pulse' : 'bg-red-500'
            }`} />
            <span className="text-xs font-semibold text-slate-300">
              {connected ? 'Live' : 'Disconnected'}
            </span>
            <span className="text-xs text-slate-600">{filtered.length} lines</span>
          </div>
          <div className="flex items-center gap-1">
            <button
              onClick={() => setAutoScroll(v => !v)}
              title="Toggle auto-scroll"
              className={`text-[11px] px-2 py-0.5 rounded transition-colors ${
                autoScroll
                  ? 'bg-slate-700 text-slate-200'
                  : 'text-slate-500 hover:text-slate-300'
              }`}
            >
              ↓ scroll
            </button>
            <button
              onClick={() => setPaused(v => !v)}
              title={paused ? 'Resume log capture' : 'Pause log capture'}
              className={`text-[11px] px-2 py-0.5 rounded transition-colors ${
                paused
                  ? 'bg-amber-800 text-amber-200'
                  : 'text-slate-500 hover:text-slate-300'
              }`}
            >
              {paused ? '▶ resume' : '⏸ pause'}
            </button>
            <button
              onClick={handleDownload}
              title="Download filtered logs"
              className="text-[11px] text-slate-500 hover:text-slate-300 px-1.5 transition-colors"
            >
              ↓ save
            </button>
            <button
              onClick={() => setLogs([])}
              title="Clear all logs"
              className="text-[11px] text-slate-500 hover:text-slate-300 px-1.5 transition-colors"
            >
              ✕ clear
            </button>
          </div>
        </div>

        <div className="px-3 py-1.5 border-b border-slate-800 flex-shrink-0 bg-slate-900/50">
          <input
            type="search"
            value={textFilter}
            onChange={(e) => setTextFilter(e.target.value)}
            placeholder="Search log messages…"
            aria-label="Search log messages"
            className="w-full text-xs bg-slate-800 text-slate-200 border border-slate-600 rounded px-2 py-1 mb-1.5"
          />
          <input
            type="text"
            value={requestFilter}
            onChange={(e) => setRequestFilter(e.target.value)}
            placeholder="Filter by request ID…"
            aria-label="Filter by request ID"
            className="w-full text-xs bg-slate-800 text-slate-200 border border-slate-600 rounded px-2 py-1"
          />
        </div>

        {/* Filter pills */}
        <div className="flex items-center gap-1 px-3 py-1.5 border-b border-slate-800 flex-shrink-0 bg-slate-900/50">
          {FILTERS.map(lvl => {
            const count = counts[lvl] ?? (lvl === 'ALL' ? logs.length : 0)
            const active = filter === lvl
            const activeStyle =
              lvl === 'ERROR' ? 'bg-red-900 text-red-200 border-red-700' :
              lvl === 'WARN'  ? 'bg-yellow-900 text-yellow-200 border-yellow-700' :
              lvl === 'DEBUG' ? 'bg-slate-700 text-slate-200 border-slate-500' :
              'bg-indigo-900 text-indigo-100 border-indigo-600'
            return (
              <button
                key={lvl}
                onClick={() => setFilter(lvl)}
                className={`text-[11px] px-2 py-0.5 rounded border font-medium transition-colors ${
                  active
                    ? activeStyle
                    : 'border-transparent text-slate-500 hover:text-slate-300'
                }`}
              >
                {lvl}
                {count > 0 && (
                  <span className="ml-1 opacity-60">{count > 999 ? '999+' : count}</span>
                )}
              </button>
            )
          })}
          {phaseIds.length > 0 && (
            <select
              value={phaseFilter}
              onChange={(e) => setPhaseFilter(e.target.value)}
              className="text-[10px] bg-slate-800 text-slate-300 border border-slate-600 rounded px-1 py-0.5"
              aria-label="Filter by phase"
            >
              <option value="ALL">All phases</option>
              {phaseIds.map((id) => (
                <option key={id} value={id}>{id}</option>
              ))}
            </select>
          )}
          {projectIds.length > 0 && (
            <select
              value={projectFilter}
              onChange={(e) => setProjectFilter(e.target.value)}
              className="text-[10px] bg-slate-800 text-slate-300 border border-slate-600 rounded px-1 py-0.5"
              aria-label="Filter by knowledge base"
            >
              <option value="ALL">All KBs</option>
              {projectIds.map((id) => (
                <option key={id} value={id}>{id}</option>
              ))}
            </select>
          )}
          <div className={`flex items-center gap-2 text-[10px] ${projectIds.length === 0 && phaseIds.length === 0 ? 'ml-auto' : ''}`}>
            <span className="text-blue-400 bg-blue-900/50 px-1 rounded">API</span>
            <span className="text-emerald-400 bg-emerald-900/50 px-1 rounded">UI</span>
          </div>
        </div>

        {/* Log entries */}
        <div
          ref={listRef}
          onScroll={(e) => {
            const el   = e.currentTarget
            const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 30
            if (!atBottom && autoScroll) setAutoScroll(false)
            if (atBottom  && !autoScroll) setAutoScroll(true)
          }}
          className="flex-1 overflow-y-auto py-1 space-y-px"
        >
          {filtered.length === 0 ? (
            <div className="text-slate-600 text-xs text-center pt-12 select-none">
              {connected ? 'No logs yet — waiting…' : 'Connecting to API…'}
            </div>
          ) : (
            filtered.map((entry, i) => <LogLine key={i} entry={entry} />)
          )}
        </div>

        {/* Footer */}
        <div className="px-3 py-1.5 border-t border-slate-800 flex-shrink-0 bg-slate-900/50">
          <p className="text-[10px] text-slate-600 text-center select-none">
            Showing last {MAX_ENTRIES} entries · <span className="text-blue-500">API</span> = backend · <span className="text-emerald-500">UI</span> = browser console
          </p>
        </div>
      </div>
    </div>
  )
}

LogLine.propTypes = {
  entry: PropTypes.shape({
    level: PropTypes.string,
    message: PropTypes.string,
    module: PropTypes.string,
    phase: PropTypes.string,
    project_id: PropTypes.string,
    request_id: PropTypes.string,
    source: PropTypes.string,
    time: PropTypes.string,
  }).isRequired,
}
