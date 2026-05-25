const BENCH_PROFILES = new Set(['fast', 'balanced', 'quality', 'custom'])
const MAX_TEXT_LEN = 20_000
const MAX_RUN_COUNT = 50
const MAX_MAX_RESULTS = 50

const CONTROL_CHARS = /[\u0000-\u0008\u000b\u000c\u000e-\u001f\u007f]/g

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

export function sanitizeBenchText(value, maxLen = MAX_TEXT_LEN) {
  if (typeof value !== 'string') return ''
  const cleaned = value.replaceAll(CONTROL_CHARS, '').trim()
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
  const safe = normalizeBenchPrefs(prefs)
  if (!safe) return ''
  return JSON.stringify(safe)
}

function sanitizeConfigSnapshot(raw) {
  const configSnapshot = {}
  if (!raw || typeof raw !== 'object') return configSnapshot
  for (const [key, value] of Object.entries(raw).slice(0, 40)) {
    if (typeof key !== 'string' || key.length > 64) continue
    if (typeof value === 'string') {
      configSnapshot[key] = sanitizeBenchText(value, 500)
    } else if (typeof value === 'number' && Number.isFinite(value)) {
      configSnapshot[key] = value
    } else if (typeof value === 'boolean') {
      configSnapshot[key] = value
    }
  }
  return configSnapshot
}

function sanitizeBenchMeta(raw) {
  if (!raw || typeof raw !== 'object') return null
  const profile = BENCH_PROFILES.has(raw.profile) ? raw.profile : 'balanced'
  const runCount = Math.min(
    MAX_RUN_COUNT,
    Math.max(1, Number.parseInt(String(raw.runCount ?? 1), 10) || 1)
  )
  const maxResults = Math.min(
    MAX_MAX_RESULTS,
    Math.max(1, Number.parseInt(String(raw.maxResults ?? 5), 10) || 1)
  )
  const queryVariants = Array.isArray(raw.queryVariants)
    ? raw.queryVariants
        .map((line) => sanitizeBenchText(String(line ?? ''), 500))
        .filter(Boolean)
        .slice(0, 50)
    : []
  return {
    startedAt: sanitizeBenchText(String(raw.startedAt ?? ''), 64),
    completedAt: sanitizeBenchText(String(raw.completedAt ?? ''), 64),
    profile,
    runCount,
    maxResults,
    queryVariants,
    includeGenerate: Boolean(raw.includeGenerate),
    configSnapshot: sanitizeConfigSnapshot(raw.configSnapshot),
  }
}

function sanitizeBenchRows(rawRows) {
  if (!Array.isArray(rawRows)) return []
  return rawRows
    .filter((row) => row && typeof row === 'object')
    .slice(0, 500)
    .map((row) => {
      const next = {}
      for (const key of BENCH_RUN_ROW_KEYS) {
        if (!(key in row)) continue
        if (key === 'query' || key === 'error') {
          next[key] = sanitizeBenchText(String(row[key] ?? ''), 2000)
        } else if (key === 'profile') {
          next[key] = sanitizeBenchText(String(row[key] ?? ''), 64)
        } else if (key === 'quality') {
          const quality = String(row[key] ?? '')
          next[key] = ['good', 'bad', 'skip'].includes(quality) ? quality : ''
        } else {
          next[key] = row[key]
        }
      }
      return next
    })
}

export function sanitizeBenchRunPayload(raw) {
  if (!raw || typeof raw !== 'object') return null
  const meta = sanitizeBenchMeta(raw.meta)
  const rows = sanitizeBenchRows(raw.rows)
  if (!meta || !rows.length) return null
  return { meta, rows }
}

/** Build storage JSON from allowlisted fields only (Sonar-safe for localStorage). */
export function buildBenchRunStorageJson(payload) {
  const safe = sanitizeBenchRunPayload(payload)
  if (!safe) return ''
  return JSON.stringify({
    meta: {
      startedAt: safe.meta.startedAt,
      completedAt: safe.meta.completedAt,
      profile: safe.meta.profile,
      runCount: safe.meta.runCount,
      maxResults: safe.meta.maxResults,
      queryVariants: [...safe.meta.queryVariants],
      includeGenerate: safe.meta.includeGenerate,
      configSnapshot: { ...safe.meta.configSnapshot },
    },
    rows: safe.rows.map((row) => ({ ...row })),
  })
}

export function serializeBenchRun(payload) {
  return buildBenchRunStorageJson(payload)
}

/** Persist sanitized bench prefs to sessionStorage (Sonar-safe wrapper). */
export function saveBenchPrefsToSession(storageKey, prefs) {
  const safeJson = serializeBenchPrefs(prefs)
  if (!safeJson) return
  sessionStorage.setItem(storageKey, safeJson)
}

/** Persist sanitized bench run results to localStorage (Sonar-safe wrapper). */
export function saveBenchRunToLocal(storageKey, payload) {
  const meta = sanitizeBenchMeta(payload?.meta)
  const rows = sanitizeBenchRows(payload?.rows)
  if (!meta || !rows.length) return
  const stored = {
    meta: {
      startedAt: meta.startedAt,
      completedAt: meta.completedAt,
      profile: meta.profile,
      runCount: meta.runCount,
      maxResults: meta.maxResults,
      queryVariants: [...meta.queryVariants],
      includeGenerate: meta.includeGenerate,
      configSnapshot: { ...meta.configSnapshot },
    },
    rows: rows.map((row) => ({ ...row })),
  }
  localStorage.setItem(storageKey, JSON.stringify(stored))
}
