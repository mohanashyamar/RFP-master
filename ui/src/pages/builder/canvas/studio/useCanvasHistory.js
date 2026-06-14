import { useCallback, useRef, useState } from 'react'

export const useCanvasHistory = (maxSize = 40) => {
  const pastRef = useRef([])
  const futureRef = useRef([])
  const [canUndo, setCanUndo] = useState(false)
  const [canRedo, setCanRedo] = useState(false)

  const syncFlags = useCallback(() => {
    setCanUndo(pastRef.current.length > 0)
    setCanRedo(futureRef.current.length > 0)
  }, [])

  const takeSnapshot = useCallback(
    (snapshot) => {
      if (!snapshot) return
      pastRef.current.push(snapshot)
      if (pastRef.current.length > maxSize) {
        pastRef.current.shift()
      }
      futureRef.current = []
      syncFlags()
    },
    [maxSize, syncFlags],
  )

  const undo = useCallback(
    (current) => {
      if (!pastRef.current.length) return null
      futureRef.current.push(current)
      const previous = pastRef.current.pop()
      syncFlags()
      return previous
    },
    [syncFlags],
  )

  const redo = useCallback(
    (current) => {
      if (!futureRef.current.length) return null
      pastRef.current.push(current)
      const next = futureRef.current.pop()
      syncFlags()
      return next
    },
    [syncFlags],
  )

  const clearHistory = useCallback(() => {
    pastRef.current = []
    futureRef.current = []
    syncFlags()
  }, [syncFlags])

  return { takeSnapshot, undo, redo, canUndo, canRedo, clearHistory }
}
