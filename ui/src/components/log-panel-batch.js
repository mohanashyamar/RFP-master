import { useCallback, useEffect, useRef } from 'react'
import { normalizeLogEntries, withLogId } from './log-panel-utils'

const FLUSH_MS = 250
const MAX_BATCH = 100

/**
 * Batches rapid log lines so React is not re-rendered on every SSE/console event.
 */
export const useBatchedLogAppend = (setLogs, pausedRef, maxEntries) => {
  const bufferRef = useRef([])
  const flushTimerRef = useRef(null)

  const flush = useCallback(() => {
    flushTimerRef.current = null
    if (pausedRef.current || bufferRef.current.length === 0) return
    const batch = bufferRef.current
    bufferRef.current = []
    setLogs((prev) => {
      const next = normalizeLogEntries([...prev, ...batch])
      return next.length > maxEntries ? next.slice(-maxEntries) : next
    })
  }, [setLogs, pausedRef, maxEntries])

  const scheduleFlush = useCallback(() => {
    if (flushTimerRef.current) return
    flushTimerRef.current = setTimeout(flush, FLUSH_MS)
  }, [flush])

  const addEntry = useCallback((entry) => {
    if (pausedRef.current) return
    bufferRef.current.push(withLogId(entry))
    if (bufferRef.current.length >= MAX_BATCH) {
      flush()
      return
    }
    scheduleFlush()
  }, [flush, pausedRef, scheduleFlush])

  useEffect(() => () => {
    if (flushTimerRef.current) clearTimeout(flushTimerRef.current)
  }, [])

  return addEntry
}

export const hasActiveTextSelection = () => {
  const sel = globalThis.window?.getSelection?.()
  return Boolean(sel && sel.toString().length > 0)
}
