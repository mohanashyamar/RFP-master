import { useCallback, useEffect, useState } from 'react'

const loadHistory = (storageKey) => {
  try {
    const raw = localStorage.getItem(storageKey)
    if (!raw) return []
    const parsed = JSON.parse(raw)
    return Array.isArray(parsed) ? parsed.filter((q) => typeof q === 'string' && q.trim()) : []
  } catch {
    return []
  }
}

export const useQueryHistory = (storageKey, maxEntries = 10) => {
  const [history, setHistory] = useState(() => loadHistory(storageKey))

  useEffect(() => {
    setHistory(loadHistory(storageKey))
  }, [storageKey])

  const pushQuery = useCallback(
    (query) => {
      const text = String(query || '').trim()
      if (!text) return
      setHistory((prev) => {
        const next = [text, ...prev.filter((q) => q !== text)].slice(0, maxEntries)
        localStorage.setItem(storageKey, JSON.stringify(next))
        return next
      })
    },
    [storageKey, maxEntries],
  )

  const clearHistory = useCallback(() => {
    localStorage.removeItem(storageKey)
    setHistory([])
  }, [storageKey])

  return { history, pushQuery, clearHistory }
}
