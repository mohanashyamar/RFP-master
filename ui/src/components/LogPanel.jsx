import { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import PropTypes from 'prop-types'
import { hasActiveTextSelection, useBatchedLogAppend } from './log-panel-batch'
import { copyTextToClipboard, downloadLogText, formatLogLines, normalizeLogEntries } from './log-panel-utils'
import { subscribeAuthenticatedSse } from '../lib/api-client'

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

const copyButtonLabel = (copyState) => {
  if (copyState === 'copied') return '✓ copied'
  if (copyState === 'failed') return 'copy failed'
  return '⎘ copy'
}

// ── Single log line ────────────────────────────────────────────────────────────
function LogLine({ entry }) {
  const levelColor = LEVEL_TEXT[entry.level]  ?? 'text-slate-300'
  const rowBg      = LEVEL_ROW_BG[entry.level] ?? ''
  const badge      = SOURCE_BADGE[entry.source] ?? 'text-slate-200 bg-slate-800'
  const levelLabel = (entry.level ?? 'INFO').slice(0, 4)

  return (
    <div className={`flex items-start gap-1.5 px-2 py-0.5 rounded text-xs font-mono leading-relaxed ${rowBg}`}>
      <span className="text-slate-600 flex-shrink-0">{entry.time}</span>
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

function collectLevelCounts(logs) {
  return logs.reduce((acc, entry) => {
    const key = entry.level === 'WARNING' ? 'WARN' : entry.level
    acc[key] = (acc[key] ?? 0) + 1
    return acc
  }, {})
}

function useBackendLogStream(addEntry, setConnected) {
  useEffect(() => {
    const controller = new AbortController()
    let retryTimer

    const connect = async () => {
      try {
        if (controller.signal.aborted) return
        setConnected(true)
        await subscribeAuthenticatedSse('/api/logs/stream', {
          signal: controller.signal,
          onEvent: (raw) => {
            try {
              addEntry({ ...JSON.parse(raw), source: 'API' })
            } catch {
              /* malformed event — ignore */
            }
          },
          onError: () => {
            if (controller.signal.aborted) return
            setConnected(false)
            retryTimer = globalThis.setTimeout(() => {
              void connect()
            }, 3000)
          },
        })
      } catch {
        if (controller.signal.aborted) return
        setConnected(false)
        retryTimer = globalThis.setTimeout(() => {
          void connect()
        }, 3000)
      }
    }

    void connect()
    return () => {
      controller.abort()
      if (retryTimer) globalThis.clearTimeout(retryTimer)
    }
  }, [addEntry, setConnected])
}

function useLogPanelView(logs, filterState) {
  return useMemo(() => {
    const projectIds = [...new Set(logs.map((entry) => entry.project_id).filter(Boolean))]
    const phaseIds = [...new Set(logs.map((entry) => entry.phase).filter(Boolean))]
    const normalized = normalizeLogEntries(logs)
    const filtered = normalized.filter((entry) => matchesLogEntry(entry, filterState))
    const counts = collectLevelCounts(normalized)
    return { projectIds, phaseIds, filtered, counts }
  }, [logs, filterState])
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
export default function LogPanel({ embedded = false }) {
  const [open,       setOpen]       = useState(() => embedded || localStorage.getItem('logpanel') === 'open')
  const [logs,       setLogs]       = useState([])
  const [filter,     setFilter]     = useState('ALL')
  const [connected,  setConnected]  = useState(false)
  const [autoScroll, setAutoScroll] = useState(true)
  const [paused,     setPaused]     = useState(false)
  const [projectFilter, setProjectFilter] = useState('ALL')
  const [phaseFilter, setPhaseFilter] = useState('ALL')
  const [textFilter, setTextFilter] = useState('')
  const [requestFilter, setRequestFilter] = useState('')

  const listRef       = useRef(null)
  const pausedRef     = useRef(false)
  const selectingRef  = useRef(false)
  const [copyState, setCopyState] = useState('idle')

  // ── Sync paused ref ──────────────────────────────────────────────────────────
  useEffect(() => { pausedRef.current = paused }, [paused])

  // ── Persist open / closed ────────────────────────────────────────────────────
  useEffect(() => {
    if (!embedded) localStorage.setItem('logpanel', open ? 'open' : 'closed')
  }, [open, embedded])

  const addEntry = useBatchedLogAppend(setLogs, pausedRef, MAX_ENTRIES)

  useBackendLogStream(addEntry, setConnected)

  // ── Track text selection for auto-scroll without non-interactive event handlers ──
  useEffect(() => {
    const syncSelecting = () => {
      selectingRef.current = hasActiveTextSelection()
    }
    document.addEventListener('selectionchange', syncSelecting)
    return () => document.removeEventListener('selectionchange', syncSelecting)
  }, [])

  // ── Auto-scroll (skip while user is selecting text to copy) ─────────────────
  useEffect(() => {
    if (!autoScroll || !listRef.current || selectingRef.current || hasActiveTextSelection()) return
    listRef.current.scrollTop = listRef.current.scrollHeight
  }, [logs, autoScroll])

  const filterState = useMemo(
    () => ({
      filter,
      projectFilter,
      phaseFilter,
      needle: textFilter.trim().toLowerCase(),
      requestNeedle: requestFilter.trim(),
    }),
    [filter, projectFilter, phaseFilter, textFilter, requestFilter],
  )
  const { projectIds, phaseIds, filtered, counts } = useLogPanelView(logs, filterState)
  const handleDownload = useCallback(() => {
    downloadLogText(formatLogLines(filtered))
  }, [filtered])
  const handleCopy = useCallback(async () => {
    const text = formatLogLines(filtered)
    if (!text) return
    const ok = await copyTextToClipboard(text)
    setCopyState(ok ? 'copied' : 'failed')
    setTimeout(() => setCopyState('idle'), 2000)
  }, [filtered])

  return (
    <LogPanelShell
      embedded={embedded}
      open={embedded || open}
      setOpen={setOpen}
      connected={connected}
      counts={counts}
      filtered={filtered}
      logs={logs}
      filter={filter}
      setFilter={setFilter}
      autoScroll={autoScroll}
      setAutoScroll={setAutoScroll}
      paused={paused}
      setPaused={setPaused}
      textFilter={textFilter}
      setTextFilter={setTextFilter}
      requestFilter={requestFilter}
      setRequestFilter={setRequestFilter}
      projectFilter={projectFilter}
      setProjectFilter={setProjectFilter}
      phaseFilter={phaseFilter}
      setPhaseFilter={setPhaseFilter}
      projectIds={projectIds}
      phaseIds={phaseIds}
      listRef={listRef}
      selectingRef={selectingRef}
      handleDownload={handleDownload}
      handleCopy={handleCopy}
      copyState={copyState}
      setLogs={setLogs}
    />
  )
}

function filterPillStyle(level, active) {
  if (!active) return 'border-transparent text-slate-500 hover:text-slate-300'
  if (level === 'ERROR') return 'bg-red-900 text-red-200 border-red-700'
  if (level === 'WARN') return 'bg-yellow-900 text-yellow-200 border-yellow-700'
  if (level === 'DEBUG') return 'bg-slate-700 text-slate-200 border-slate-500'
  return 'bg-indigo-900 text-indigo-100 border-indigo-600'
}

function LogPanelFilterBar({
  filter,
  setFilter,
  counts,
  logs,
  phaseIds,
  phaseFilter,
  setPhaseFilter,
  projectIds,
  projectFilter,
  setProjectFilter,
}) {
  return (
    <div className="flex items-center gap-1 px-3 py-1.5 border-b border-slate-800 flex-shrink-0 bg-slate-900/50">
      {FILTERS.map((lvl) => {
        const count = counts[lvl] ?? (lvl === 'ALL' ? logs.length : 0)
        const active = filter === lvl
        return (
          <button
            key={lvl}
            onClick={() => setFilter(lvl)}
            className={`text-[11px] px-2 py-0.5 rounded border font-medium transition-colors ${filterPillStyle(lvl, active)}`}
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
  )
}

LogPanelFilterBar.propTypes = {
  filter: PropTypes.string.isRequired,
  setFilter: PropTypes.func.isRequired,
  counts: PropTypes.object.isRequired,
  logs: PropTypes.array.isRequired,
  phaseIds: PropTypes.array.isRequired,
  phaseFilter: PropTypes.string.isRequired,
  setPhaseFilter: PropTypes.func.isRequired,
  projectIds: PropTypes.array.isRequired,
  projectFilter: PropTypes.string.isRequired,
  setProjectFilter: PropTypes.func.isRequired,
}

function LogPanelShell({
  embedded,
  open,
  setOpen,
  connected,
  counts,
  filtered,
  logs,
  filter,
  setFilter,
  autoScroll,
  setAutoScroll,
  paused,
  setPaused,
  textFilter,
  setTextFilter,
  requestFilter,
  setRequestFilter,
  projectFilter,
  setProjectFilter,
  phaseFilter,
  setPhaseFilter,
  projectIds,
  phaseIds,
  listRef,
  selectingRef,
  handleDownload,
  handleCopy,
  copyState,
  setLogs,
}) {
  return (
    <div
      className={embedded
        ? 'flex h-[70vh] w-full overflow-hidden rounded-xl border border-slate-700'
        : 'fixed top-0 right-0 z-50 flex h-screen transition-transform duration-300 ease-in-out'}
      style={embedded ? undefined : { transform: open ? 'translateX(0)' : 'translateX(calc(100% - 2rem))' }}
    >
      {!embedded && (
      <button
        onClick={() => setOpen(v => !v)}
        title={open ? 'Hide log panel' : 'Show log panel'}
        className="w-8 self-end mb-24 flex-shrink-0 bg-slate-800 hover:bg-slate-700
                   text-slate-300 py-10 rounded-l-lg shadow-xl
                   flex flex-col items-center justify-center gap-2
                   border-y border-l border-slate-600 transition-colors"
      >
        <span className={`w-2 h-2 rounded-full flex-shrink-0 ${
          connected ? 'bg-green-400 shadow-[0_0_4px_#4ade80]' : 'bg-red-500'
        }`} />
        <span
          className="text-[10px] font-semibold tracking-widest uppercase"
          style={{ writingMode: 'vertical-rl', textOrientation: 'mixed' }}
        >
          {open ? '▶ hide' : 'logs ◀'}
        </span>
        {(counts.ERROR ?? 0) > 0 && (
          <span className="text-[10px] font-bold text-red-400 tabular-nums">
            {counts.ERROR > 99 ? '99+' : counts.ERROR}
          </span>
        )}
      </button>
      )}

      <div className={`${embedded ? 'w-full' : 'w-[420px]'} h-full bg-slate-950 border-l border-slate-700
                      flex flex-col shadow-2xl overflow-hidden`}>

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
              type="button"
              onClick={handleCopy}
              disabled={filtered.length === 0}
              title="Copy filtered logs to clipboard"
              className="text-[11px] text-slate-500 hover:text-slate-300 px-1.5 transition-colors disabled:opacity-40"
            >
              {copyButtonLabel(copyState)}
            </button>
            <button
              type="button"
              onClick={handleDownload}
              disabled={filtered.length === 0}
              title="Download filtered logs"
              className="text-[11px] text-slate-500 hover:text-slate-300 px-1.5 transition-colors disabled:opacity-40"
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

        <LogPanelFilterBar
          filter={filter}
          setFilter={setFilter}
          counts={counts}
          logs={logs}
          phaseIds={phaseIds}
          phaseFilter={phaseFilter}
          setPhaseFilter={setPhaseFilter}
          projectIds={projectIds}
          projectFilter={projectFilter}
          setProjectFilter={setProjectFilter}
        />

        {/* Log entries */}
        <div
          ref={listRef}
          onScroll={(e) => {
            const el   = e.currentTarget
            const atBottom = el.scrollHeight - el.scrollTop - el.clientHeight < 30
            if (!atBottom && autoScroll) setAutoScroll(false)
            if (atBottom  && !autoScroll && !hasActiveTextSelection()) setAutoScroll(true)
          }}
          className="flex-1 overflow-y-auto py-1 space-y-px select-text cursor-text"
        >
          <div role="log" aria-label="Log entries" aria-live="polite" className="space-y-px">
          {filtered.length === 0 ? (
            <div className="text-slate-600 text-xs text-center pt-12 select-none">
              {connected ? 'No logs yet — waiting…' : 'Connecting to API…'}
            </div>
          ) : (
            filtered.map((entry) => (
              <LogLine
                key={entry.id}
                entry={entry}
              />
            ))
          )}
          </div>
        </div>

        {/* Footer */}
        <div className="px-3 py-1.5 border-t border-slate-800 flex-shrink-0 bg-slate-900/50">
          <p className="text-[10px] text-slate-600 text-center select-none">
            Showing last {MAX_ENTRIES} entries · <span className="text-blue-500">API</span> = backend stream
          </p>
        </div>
      </div>
    </div>
  )
}

LogPanelShell.propTypes = {
  embedded: PropTypes.bool,
  open: PropTypes.bool.isRequired,
  setOpen: PropTypes.func.isRequired,
  connected: PropTypes.bool.isRequired,
  counts: PropTypes.object.isRequired,
  filtered: PropTypes.array.isRequired,
  logs: PropTypes.array.isRequired,
  filter: PropTypes.string.isRequired,
  setFilter: PropTypes.func.isRequired,
  autoScroll: PropTypes.bool.isRequired,
  setAutoScroll: PropTypes.func.isRequired,
  paused: PropTypes.bool.isRequired,
  setPaused: PropTypes.func.isRequired,
  textFilter: PropTypes.string.isRequired,
  setTextFilter: PropTypes.func.isRequired,
  requestFilter: PropTypes.string.isRequired,
  setRequestFilter: PropTypes.func.isRequired,
  projectFilter: PropTypes.string.isRequired,
  setProjectFilter: PropTypes.func.isRequired,
  phaseFilter: PropTypes.string.isRequired,
  setPhaseFilter: PropTypes.func.isRequired,
  projectIds: PropTypes.array.isRequired,
  phaseIds: PropTypes.array.isRequired,
  listRef: PropTypes.shape({ current: PropTypes.instanceOf(Element) }),
  selectingRef: PropTypes.shape({ current: PropTypes.bool }),
  handleDownload: PropTypes.func.isRequired,
  handleCopy: PropTypes.func.isRequired,
  copyState: PropTypes.oneOf(['idle', 'copied', 'failed']).isRequired,
  setLogs: PropTypes.func.isRequired,
}

LogPanel.propTypes = {
  embedded: PropTypes.bool,
}

LogLine.propTypes = {
  entry: PropTypes.shape({
    id: PropTypes.string,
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
