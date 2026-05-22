import { useEffect, useMemo } from 'react'
import { getCanvasStorageKey, saveCanvasPositions } from '../lib/canvas-persistence'

export const useCanvasPositions = (nodes, scope, designVersion) => {
  const storageKey = useMemo(
    () => (scope ? getCanvasStorageKey(scope, designVersion ?? 1) : null),
    [scope, designVersion],
  )

  useEffect(() => {
    if (!storageKey || !nodes?.length) return
    const timer = globalThis.setTimeout(() => saveCanvasPositions(storageKey, nodes), 400)
    return () => globalThis.clearTimeout(timer)
  }, [nodes, storageKey])

  return storageKey
}
