import { useEffect, useRef } from 'react'

/**
 * Poll `pollFn` every `intervalMs` until `shouldStop()` returns true or the component unmounts.
 */
export const usePolling = (pollFn, intervalMs, shouldStop, enabled = true) => {
  const pollRef = useRef(null)
  const pollFnRef = useRef(pollFn)
  const shouldStopRef = useRef(shouldStop)

  pollFnRef.current = pollFn
  shouldStopRef.current = shouldStop

  useEffect(() => {
    if (!enabled) {
      return undefined
    }
    const clearPollInterval = () => {
      if (pollRef.current) {
        clearInterval(pollRef.current)
        pollRef.current = null
      }
    }
    const tick = async () => {
      if (shouldStopRef.current()) {
        clearPollInterval()
        return
      }
      try {
        await pollFnRef.current()
      } catch {
        /* caller handles errors */
      }
      if (shouldStopRef.current()) {
        clearPollInterval()
      }
    }
    void tick()
    pollRef.current = setInterval(tick, intervalMs)
    return clearPollInterval
  }, [intervalMs, enabled])
}
