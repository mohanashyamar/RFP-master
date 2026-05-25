import {
  parseBenchPrefsFromStorage,
  sanitizeBenchRunPayload,
} from './bench-storage'
import { benchGenerate, benchSearch } from '../studio/bench-api'

export const BENCH_STORAGE_KEY = 'bench-benchmark-prefs'
export const BENCH_RUNS_KEY = 'bench-benchmark-last-run'

export const PROFILE_PRESETS = {
  fast: {
    label: 'Fast',
    description: 'Lowest latency, minimal expansion',
    maxResults: 3,
    queryVariants: [],
  },
  balanced: {
    label: 'Balanced',
    description: 'Moderate expansion and result depth',
    maxResults: 5,
    queryVariants: ['policy details', 'compliance requirements'],
  },
  quality: {
    label: 'Quality',
    description: 'Highest recall oriented expansion',
    maxResults: 8,
    queryVariants: [
      'company policy details',
      'compliance certification requirement',
      'technical specification details',
      'previous rfp answer context',
    ],
  },
  custom: {
    label: 'Custom',
    description: 'Use manual settings below',
    maxResults: 5,
    queryVariants: [],
  },
}

export function formatMs(value) {
  if (value == null || Number.isNaN(value)) return '—'
  return `${Number(value).toFixed(2)} ms`
}

export function percentile(values, p) {
  if (!values.length) return 0
  const sorted = [...values].sort((a, b) => a - b)
  const idx = Math.min(sorted.length - 1, Math.ceil((p / 100) * sorted.length) - 1)
  return sorted[Math.max(0, idx)]
}

export function statusBadgeClass(status) {
  if (status === 'ok') return 'bg-green-50 text-green-700'
  if (status === 'no_match') return 'bg-amber-50 text-amber-700'
  if (status === 'empty_kb') return 'bg-slate-50 text-slate-500'
  return 'bg-red-50 text-red-700'
}

export function loadBenchRun() {
  try {
    const raw = localStorage.getItem(BENCH_RUNS_KEY)
    if (!raw) return null
    return sanitizeBenchRunPayload(JSON.parse(raw))
  } catch {
    return null
  }
}

export function loadBenchPrefs() {
  return parseBenchPrefsFromStorage(sessionStorage.getItem(BENCH_STORAGE_KEY))
}

export function toCsv(rows) {
  const header = [
    'profile',
    'query',
    'run_index',
    'status',
    'total_ms',
    'retrieval_ms',
    'rerank_ms',
    'top_score',
    'used_rescue',
    'generate_enabled',
    'generate_elapsed_ms',
    'error',
  ]
  const lines = [header.join(',')]
  for (const row of rows) {
    const values = [
      row.profile,
      row.query,
      row.runIndex,
      row.status,
      row.totalMs,
      row.retrievalMs,
      row.rerankMs,
      row.topScore,
      row.usedRescue,
      row.generateEnabled,
      row.generateElapsedMs,
      row.error || '',
    ].map((value) => `"${String(value ?? '').replaceAll('"', '""')}"`)
    lines.push(values.join(','))
  }
  return lines.join('\n')
}

export function downloadFile(filename, content, contentType) {
  const blob = new Blob([content], { type: contentType })
  const url = URL.createObjectURL(blob)
  const anchor = document.createElement('a')
  anchor.href = url
  anchor.download = filename
  document.body.appendChild(anchor)
  anchor.click()
  anchor.remove()
  URL.revokeObjectURL(url)
}

export function getBenchmarkStatusText(running, cancelled, progress) {
  if (running) return `Running ${progress.current}/${progress.total}...`
  if (cancelled) return `Cancelled after ${progress.current}/${progress.total} runs`
  return 'Ready'
}

export async function fetchConfigSnapshot(signal) {
  try {
    const configResp = await fetch('/api/config', { signal })
    if (configResp.ok) {
      return configResp.json()
    }
  } catch (err) {
    if (err.name === 'AbortError') throw err
  }
  return {}
}

async function executeBenchmarkRow({
  profile,
  query,
  runIndex,
  includeGenerate,
  effectiveMaxResults,
  effectiveVariants,
  signal,
}) {
  const row = {
    profile,
    query,
    runIndex,
    status: 'error',
    totalMs: 0,
    retrievalMs: 0,
    rerankMs: 0,
    topScore: 0,
    usedRescue: false,
    generateEnabled: includeGenerate,
    generateElapsedMs: 0,
    error: '',
  }
  try {
    const searchBody = await benchSearch(
      {
        query,
        max_results: effectiveMaxResults,
        query_variants: effectiveVariants,
      },
      { signal }
    )
    row.status = searchBody.status || 'unknown'
    row.totalMs = Number(searchBody?.metadata?.total_ms || 0)
    row.retrievalMs = Number(searchBody?.metadata?.retrieval_ms || 0)
    row.rerankMs = Number(searchBody?.metadata?.rerank_ms || 0)
    row.topScore = Number(searchBody?.metadata?.top_score || 0)
    row.usedRescue = Boolean(searchBody?.metadata?.used_rescue)
    if (includeGenerate) {
      const generateBody = await benchGenerate(
        {
          question: query,
          max_results: effectiveMaxResults,
        },
        { signal }
      )
      row.generateElapsedMs = Number(generateBody.generation_ms || 0)
    }
  } catch (err) {
    if (err.name === 'AbortError') throw err
    row.error = String(err.message || err)
  }
  return row
}

export async function collectBenchmarkRows({
  profile,
  parsedQueries,
  runCount,
  includeGenerate,
  effectiveMaxResults,
  effectiveVariants,
  signal,
  onProgress,
}) {
  const allRows = []
  let completed = 0
  const totalRuns = parsedQueries.length * runCount
  for (let runIndex = 1; runIndex <= runCount; runIndex += 1) {
    for (const query of parsedQueries) {
      if (signal.aborted) break
      const row = await executeBenchmarkRow({
        profile,
        query,
        runIndex,
        includeGenerate,
        effectiveMaxResults,
        effectiveVariants,
        signal,
      })
      allRows.push(row)
      completed += 1
      onProgress({ current: completed, total: totalRuns, rows: [...allRows] })
    }
    if (signal.aborted) break
  }
  return allRows
}
