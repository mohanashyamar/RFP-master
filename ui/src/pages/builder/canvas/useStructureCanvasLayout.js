import { useEffect, useLayoutEffect, useRef, useState } from 'react'

export function useStructureCanvasLayout({
  compactChrome,
  chromeRef,
  chromeLayoutKey,
  structureRules,
  canvasAreaRef,
  scheduleStructureFit,
}) {
  const [canvasHeight, setCanvasHeight] = useState('calc(100vh - 9rem)')
  const fitDebounceRef = useRef(null)

  useLayoutEffect(() => {
    if (compactChrome) return undefined
    const el = chromeRef?.current
    if (!el) return undefined
    const updateHeight = () => {
      const top = el.getBoundingClientRect().bottom
      setCanvasHeight(`calc(100vh - ${Math.ceil(top)}px)`)
    }
    updateHeight()
    const observer = new ResizeObserver(updateHeight)
    observer.observe(el)
    return () => observer.disconnect()
  }, [compactChrome, chromeRef, chromeLayoutKey, structureRules?.flexible])

  useEffect(() => {
    if (!compactChrome) return undefined
    const el = canvasAreaRef.current
    if (!el) return undefined
    const observer = new ResizeObserver(() => {
      clearTimeout(fitDebounceRef.current)
      fitDebounceRef.current = setTimeout(() => {
        scheduleStructureFit()
      }, 250)
    })
    observer.observe(el)
    return () => {
      observer.disconnect()
      clearTimeout(fitDebounceRef.current)
    }
  }, [compactChrome, canvasAreaRef, scheduleStructureFit])

  return { canvasHeight }
}
