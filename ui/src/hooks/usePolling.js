import { useEffect, useRef } from 'react'

/**
 * Poll `pollFn` every `intervalMs` until `shouldStop()` returns true or the component unmounts.
 */
export const usePolling = (pollFn, intervalMs, shouldStop) => {
  const pollRef = useRef(null)
  const pollFnRef = useRef(pollFn)
  const shouldStopRef = useRef(shouldStop)

  pollFnRef.current = pollFn
  shouldStopRef.current = shouldStop

  useEffect(() => {
    const tick = async () => {
      try {
        await pollFnRef.current()
      } catch {
        /* caller handles errors */
      }
      if (shouldStopRef.current()) {
        if (pollRef.current) {
          clearInterval(pollRef.current)
          pollRef.current = null
        }
      }
    }
    pollRef.current = setInterval(tick, intervalMs)
    return () => {
      if (pollRef.current) {
        clearInterval(pollRef.current)
        pollRef.current = null
      }
    }
  }, [intervalMs])
}
