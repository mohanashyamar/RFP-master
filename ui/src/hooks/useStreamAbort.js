import { useCallback, useEffect, useRef } from 'react'

export const STREAM_TIMEOUT_MS = 120_000

/**
 * Abort in-flight streams on re-query or unmount; optional generation timeout.
 */
export const useStreamAbort = (timeoutMs = STREAM_TIMEOUT_MS) => {
  const abortRef = useRef(null)
  const timeoutRef = useRef(null)

  const clearStreamTimeout = useCallback(() => {
    if (timeoutRef.current) {
      clearTimeout(timeoutRef.current)
      timeoutRef.current = null
    }
  }, [])

  const abortStream = useCallback(() => {
    clearStreamTimeout()
    if (abortRef.current) {
      abortRef.current.abort()
      abortRef.current = null
    }
  }, [clearStreamTimeout])

  const beginStream = useCallback(() => {
    abortStream()
    const controller = new AbortController()
    abortRef.current = controller
    if (timeoutMs > 0) {
      timeoutRef.current = setTimeout(() => {
        controller.abort()
      }, timeoutMs)
    }
    return controller.signal
  }, [abortStream, timeoutMs])

  const endStream = useCallback(() => {
    clearStreamTimeout()
    abortRef.current = null
  }, [clearStreamTimeout])

  useEffect(() => () => abortStream(), [abortStream])

  return { beginStream, endStream, abortStream }
}
