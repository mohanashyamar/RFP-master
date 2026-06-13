/** Formatting and clipboard helpers for LogPanel. */

let logIdCounter = 0

export const createLogId = () => {
  if (globalThis.crypto?.randomUUID) {
    return `log-${globalThis.crypto.randomUUID()}`
  }
  logIdCounter += 1
  return `log-${Date.now()}-${logIdCounter}-${Math.random().toString(36).slice(2, 9)}`
}

export const withLogId = (entry) => ({
  ...entry,
  id: entry.id || createLogId(),
})

/** Guarantee unique React keys after HMR, backfill, or legacy rows missing ids. */
export const normalizeLogEntries = (entries) => {
  const seen = new Set()
  return entries.map((entry) => {
    let id = entry.id
    if (!id || seen.has(id)) {
      id = createLogId()
    }
    seen.add(id)
    return id === entry.id ? entry : { ...entry, id }
  })
}

export const formatLogEntryLine = (entry) => {
  const parts = [
    entry.time,
    entry.source,
    entry.level,
    entry.project_id,
    entry.phase,
    entry.module,
    entry.request_id ? `#${entry.request_id}` : '',
    entry.message,
  ].filter(Boolean)
  return parts.join('\t')
}

export const formatLogLines = (entries) =>
  entries.map(formatLogEntryLine).join('\n')

export const copyTextToClipboard = async (text) => {
  const value = String(text || '')
  if (!value) return false
  try {
    await navigator.clipboard.writeText(value)
    return true
  } catch {
    return false
  }
}

export const downloadLogText = (text) => {
  const blob = new Blob([text], { type: 'text/plain' })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = `rag-studio-logs-${Date.now()}.txt`
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}
