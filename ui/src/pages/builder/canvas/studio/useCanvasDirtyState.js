import { useCallback, useEffect, useRef, useState } from 'react'

export const useCanvasDirtyState = (snapshot) => {
  const baselineRef = useRef('')
  const [isDirty, setIsDirty] = useState(false)
  const serialized = JSON.stringify(snapshot ?? null)

  useEffect(() => {
    if (!baselineRef.current) {
      baselineRef.current = serialized
      setIsDirty(false)
      return
    }
    setIsDirty(serialized !== baselineRef.current)
  }, [serialized])

  const markClean = useCallback(() => {
    baselineRef.current = serialized
    setIsDirty(false)
  }, [serialized])

  const resetBaseline = useCallback((nextSnapshot) => {
    baselineRef.current = JSON.stringify(nextSnapshot ?? null)
    setIsDirty(false)
  }, [])

  useEffect(() => {
    if (!isDirty) return undefined
    const handleBeforeUnload = (event) => {
      event.preventDefault()
      event.returnValue = ''
    }
    globalThis.addEventListener('beforeunload', handleBeforeUnload)
    return () => globalThis.removeEventListener('beforeunload', handleBeforeUnload)
  }, [isDirty])

  return { isDirty, markClean, resetBaseline }
}
