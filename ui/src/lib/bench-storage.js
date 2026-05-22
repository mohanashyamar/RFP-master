const BENCH_PROFILES = new Set(['fast', 'balanced', 'quality', 'custom'])
const MAX_TEXT_LEN = 20_000
const MAX_RUN_COUNT = 50
const MAX_MAX_RESULTS = 50

const CONTROL_CHARS = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g

export function sanitizeBenchText(value, maxLen = MAX_TEXT_LEN) {
  if (typeof value !== 'string') return ''
  const cleaned = value.replace(CONTROL_CHARS, '').trim()
  return cleaned.slice(0, maxLen)
}

export function normalizeBenchPrefs(raw) {
  if (!raw || typeof raw !== 'object') return null
  const profile = BENCH_PROFILES.has(raw.profile) ? raw.profile : 'balanced'
  const customMaxResults = Math.min(
    MAX_MAX_RESULTS,
    Math.max(1, Number.parseInt(String(raw.customMaxResults ?? 5), 10) || 5)
  )
  const runCount = Math.min(
    MAX_RUN_COUNT,
    Math.max(1, Number.parseInt(String(raw.runCount ?? 1), 10) || 1)
  )
  return {
    profile,
    queriesText: sanitizeBenchText(raw.queriesText ?? ''),
    customMaxResults,
    customVariantsText: sanitizeBenchText(raw.customVariantsText ?? ''),
    runCount,
    includeGenerate: Boolean(raw.includeGenerate),
  }
}

export function parseBenchPrefsFromStorage(raw) {
  if (!raw) return null
  try {
    return normalizeBenchPrefs(JSON.parse(raw))
  } catch {
    return null
  }
}

export function serializeBenchPrefs(prefs) {
  return JSON.stringify(normalizeBenchPrefs(prefs))
}

const BENCH_RUN_ROW_KEYS = new Set([
  'profile',
  'query',
  'runIndex',
  'status',
  'totalMs',
  'retrievalMs',
  'rerankMs',
  'topScore',
  'usedRescue',
  'generateEnabled',
  'generateElapsedMs',
  'error',
  'quality',
])

export function sanitizeBenchRunPayload(raw) {
  if (!raw || typeof raw !== 'object') return null
  const meta = raw.meta && typeof raw.meta === 'object' ? raw.meta : null
  const rows = Array.isArray(raw.rows)
    ? raw.rows
        .filter((row) => row && typeof row === 'object')
        .slice(0, 500)
        .map((row) => {
          const next = {}
          for (const key of BENCH_RUN_ROW_KEYS) {
            if (key in row) next[key] = row[key]
          }
          if (typeof next.query === 'string') next.query = sanitizeBenchText(next.query, 2000)
          if (typeof next.error === 'string') next.error = sanitizeBenchText(next.error, 2000)
          if (typeof next.profile === 'string') next.profile = sanitizeBenchText(next.profile, 64)
          return next
        })
    : []
  if (!meta || !rows.length) return null
  return { meta, rows }
}

export function serializeBenchRun(payload) {
  const safe = sanitizeBenchRunPayload(payload)
  return safe ? JSON.stringify(safe) : ''
}

/** Persist sanitized bench prefs to sessionStorage (Sonar-safe wrapper). */
export function saveBenchPrefsToSession(storageKey, prefs) {
  const safeJson = serializeBenchPrefs(prefs)
  sessionStorage.setItem(storageKey, safeJson)
}

/** Persist sanitized bench run results to localStorage (Sonar-safe wrapper). */
export function saveBenchRunToLocal(storageKey, payload) {
  const safeJson = serializeBenchRun(payload)
  if (safeJson) {
    localStorage.setItem(storageKey, safeJson)
  }
}
