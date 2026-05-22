import { useEffect, useMemo, useRef, useState } from 'react'
import {
  parseBenchPrefsFromStorage,
  sanitizeBenchRunPayload,
  serializeBenchPrefs,
  serializeBenchRun,
} from '../lib/bench-storage'
import { benchGenerate, benchSearch, benchStatus } from '../studio/bench-api'

const BENCH_STORAGE_KEY = 'bench-benchmark-prefs'
const BENCH_RUNS_KEY = 'bench-benchmark-last-run'

const PROFILE_PRESETS = {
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

function formatMs(value) {
  if (value == null || Number.isNaN(value)) return '—'
  return `${Number(value).toFixed(2)} ms`
}

function percentile(values, p) {
  if (!values.length) return 0
  const sorted = [...values].sort((a, b) => a - b)
  const idx = Math.min(sorted.length - 1, Math.ceil((p / 100) * sorted.length) - 1)
  return sorted[Math.max(0, idx)]
}

function statusBadgeClass(status) {
  if (status === 'ok') return 'bg-green-50 text-green-700'
  if (status === 'no_match') return 'bg-amber-50 text-amber-700'
  if (status === 'empty_kb') return 'bg-slate-50 text-slate-500'
  return 'bg-red-50 text-red-700'
}

function loadBenchRun() {
  try {
    const raw = localStorage.getItem(BENCH_RUNS_KEY)
    if (!raw) return null
    return sanitizeBenchRunPayload(JSON.parse(raw))
  } catch {
    return null
  }
}

function loadBenchPrefs() {
  return parseBenchPrefsFromStorage(sessionStorage.getItem(BENCH_STORAGE_KEY))
}

function toCsv(rows) {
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

function downloadFile(filename, content, contentType) {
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

export default function Benchmark() {
  const [profile, setProfile] = useState(() => loadBenchPrefs()?.profile ?? 'balanced')
  const [queriesText, setQueriesText] = useState(
    () =>
      loadBenchPrefs()?.queriesText ??
      'offshore operations partner capabilities\nsecurity and compliance certifications'
  )
  const [customMaxResults, setCustomMaxResults] = useState(() => loadBenchPrefs()?.customMaxResults ?? 5)
  const [customVariantsText, setCustomVariantsText] = useState(
    () => loadBenchPrefs()?.customVariantsText ?? ''
  )
  const [runCount, setRunCount] = useState(() => loadBenchPrefs()?.runCount ?? 1)
  const [includeGenerate, setIncludeGenerate] = useState(() => Boolean(loadBenchPrefs()?.includeGenerate))
  const [running, setRunning] = useState(false)
  const [cancelled, setCancelled] = useState(false)
  const [progress, setProgress] = useState({ current: 0, total: 0 })
  const savedRun = loadBenchRun()
  const [rows, setRows] = useState(() => savedRun?.rows ?? [])
  const [meta, setMeta] = useState(() => savedRun?.meta ?? null)
  const [error, setError] = useState('')
  const [benchReady, setBenchReady] = useState(null)
  const abortRef = useRef(null)

  useEffect(() => {
    sessionStorage.setItem(
      BENCH_STORAGE_KEY,
      serializeBenchPrefs({
        profile,
        queriesText,
        customMaxResults,
        customVariantsText,
        runCount,
        includeGenerate,
      })
    )
  }, [profile, queriesText, customMaxResults, customVariantsText, runCount, includeGenerate])

  useEffect(() => {
    let cancelled = false
    benchStatus()
      .then((data) => {
        if (!cancelled) {
          const count = Number(data?.chunk_count ?? 0)
          setBenchReady(count > 0)
        }
      })
      .catch(() => {
        if (!cancelled) setBenchReady(false)
      })
    return () => {
      cancelled = true
    }
  }, [])

  const parsedQueries = useMemo(
    () => queriesText.split('\n').map((line) => line.trim()).filter(Boolean),
    [queriesText]
  )

  const parsedCustomVariants = useMemo(
    () => customVariantsText.split('\n').map((line) => line.trim()).filter(Boolean),
    [customVariantsText]
  )

  const activePreset = PROFILE_PRESETS[profile]
  const effectiveMaxResults = profile === 'custom' ? customMaxResults : activePreset.maxResults
  const effectiveVariants =
    profile === 'custom' ? parsedCustomVariants : activePreset.queryVariants

  const summary = useMemo(() => {
    if (!rows.length) return null
    const okRows = rows.filter((row) => row.status === 'ok')
    const totals = okRows.map((row) => Number(row.totalMs || 0))
    const reranks = okRows.map((row) => Number(row.rerankMs || 0))
    const topScores = okRows.map((row) => Number(row.topScore || 0))
    const successCount = okRows.length
    const total = rows.length
    const average = (arr) => (arr.length ? arr.reduce((a, b) => a + b, 0) / arr.length : 0)
    return {
      count: total,
      successCount,
      successRatio: total ? (successCount / total) * 100 : 0,
      avgTotalMs: average(totals),
      p50TotalMs: percentile(totals, 50),
      p95TotalMs: percentile(totals, 95),
      avgRerankMs: average(reranks),
      avgTopScore: average(topScores),
    }
  }, [rows])

  const persistRun = (nextRows, nextMeta = meta) => {
    if (!nextMeta || !nextRows.length) return
    const serialized = serializeBenchRun({ meta: nextMeta, rows: nextRows })
    if (serialized) localStorage.setItem(BENCH_RUNS_KEY, serialized)
  }

  const setRowQuality = (index, quality) => {
    setRows((prev) => {
      const next = prev.map((row, i) => (i === index ? { ...row, quality } : row))
      persistRun(next)
      return next
    })
  }

  const clearSavedRun = () => {
    localStorage.removeItem(BENCH_RUNS_KEY)
    setRows([])
    setMeta(null)
  }

  const cancelBenchmark = () => {
    abortRef.current?.abort()
  }

  const runBenchmark = async () => {
    if (!parsedQueries.length) {
      setError('Enter at least one query (one per line).')
      return
    }
    abortRef.current = new AbortController()
    const { signal } = abortRef.current
    setRunning(true)
    setCancelled(false)
    setError('')
    setRows([])
    const startedAt = new Date().toISOString()
    const totalRuns = parsedQueries.length * runCount
    setProgress({ current: 0, total: totalRuns })
    try {
      let configSnapshot = {}
      try {
        const configResp = await fetch('/api/config', { signal })
        if (configResp.ok) {
          configSnapshot = await configResp.json()
        }
      } catch (err) {
        if (err.name === 'AbortError') throw err
      }
      const allRows = []
      let completed = 0
      for (let runIndex = 1; runIndex <= runCount; runIndex += 1) {
        for (const query of parsedQueries) {
          if (signal.aborted) break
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
          allRows.push(row)
          completed += 1
          setProgress({ current: completed, total: totalRuns })
          setRows([...allRows])
        }
        if (signal.aborted) break
      }
      if (!signal.aborted) {
        const nextMeta = {
          startedAt,
          completedAt: new Date().toISOString(),
          profile,
          runCount,
          maxResults: effectiveMaxResults,
          queryVariants: effectiveVariants,
          includeGenerate,
          configSnapshot,
        }
        setMeta(nextMeta)
        persistRun(allRows, nextMeta)
      }
    } catch (err) {
      if (err.name === 'AbortError') {
        setCancelled(true)
      } else {
        setError(String(err.message || err))
      }
    }
    setRunning(false)
    abortRef.current = null
  }

  const exportJson = () => {
    const payload = {
      meta,
      summary,
      rows,
    }
    downloadFile(
      `benchmark-${Date.now()}.json`,
      JSON.stringify(payload, null, 2),
      'application/json'
    )
  }

  const exportCsv = () => {
    downloadFile(`benchmark-${Date.now()}.csv`, toCsv(rows), 'text/csv')
  }

  return (
    <div className="space-y-5">
      {benchReady === false && (
        <div
          role="status"
          className="bg-amber-50 border border-amber-200 rounded-lg px-4 py-3 text-sm text-amber-800"
        >
          Playground index is empty or not loaded. Go to <strong>Playground corpus</strong>, upload
          files, and run Ingest before benchmarking.
        </div>
      )}

      <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
        <div className="grid grid-cols-2 gap-4">
          <div>
            <label className="text-xs font-medium text-slate-700 block mb-1">Profile</label>
            <select
              value={profile}
              onChange={(event) => setProfile(event.target.value)}
              className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
            >
              {Object.entries(PROFILE_PRESETS).map(([value, preset]) => (
                <option key={value} value={value}>
                  {preset.label}
                </option>
              ))}
            </select>
            <p className="text-xs text-slate-400 mt-1">{activePreset.description}</p>
          </div>
          <div>
            <label className="text-xs font-medium text-slate-700 block mb-1">Run Count</label>
            <input
              type="number"
              min="1"
              max="10"
              value={runCount}
              onChange={(event) =>
                setRunCount(Math.min(10, Math.max(1, Number(event.target.value) || 1)))
              }
              className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500"
            />
          </div>
        </div>

        <div className="grid grid-cols-2 gap-4">
          <div>
            <label className="text-xs font-medium text-slate-700 block mb-1">Max Results</label>
            <input
              type="number"
              min="1"
              max="20"
              disabled={profile !== 'custom'}
              value={effectiveMaxResults}
              onChange={(event) => setCustomMaxResults(Math.max(1, Number(event.target.value) || 1))}
              className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-white focus:outline-none focus:ring-2 focus:ring-indigo-500 disabled:bg-slate-100 disabled:text-slate-400"
            />
            {profile !== 'custom' && (
              <p className="text-xs text-slate-400 mt-1">Preset-controlled for selected profile.</p>
            )}
          </div>
          <div className="flex items-end">
            <label className="inline-flex items-center gap-2 text-sm text-slate-700">
              <input
                type="checkbox"
                checked={includeGenerate}
                onChange={(event) => setIncludeGenerate(event.target.checked)}
                className="rounded border-slate-300 text-indigo-600 focus:ring-indigo-500"
              />
              Include generate timing
            </label>
          </div>
        </div>

        {profile === 'custom' && (
          <div>
            <label className="text-xs font-medium text-slate-700 block mb-1">
              Query variants (one per line, optional)
            </label>
            <textarea
              rows={3}
              value={customVariantsText}
              onChange={(event) => setCustomVariantsText(event.target.value)}
              className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-slate-50 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:bg-white"
            />
            <p className="text-xs text-slate-400 mt-1">
              {parsedCustomVariants.length} variant(s)
            </p>
          </div>
        )}

        <div>
          <label className="text-xs font-medium text-slate-700 block mb-1">
            Queries (one per line)
          </label>
          <textarea
            rows={5}
            value={queriesText}
            onChange={(event) => setQueriesText(event.target.value)}
            className="w-full px-3 py-2 text-sm border border-slate-200 rounded-lg bg-slate-50 focus:outline-none focus:ring-2 focus:ring-indigo-500 focus:bg-white"
          />
          <p className="text-xs text-slate-400 mt-1">{parsedQueries.length} query(ies) detected</p>
        </div>

        <div className="flex items-center justify-between">
          <div className="text-xs text-slate-500">
            {running
              ? `Running ${progress.current}/${progress.total}...`
              : cancelled
                ? `Cancelled after ${progress.current}/${progress.total} runs`
                : 'Ready'}
          </div>
          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={exportJson}
              disabled={!rows.length || running}
              className="px-3 py-2 text-xs bg-slate-100 text-slate-700 rounded-lg hover:bg-slate-200 disabled:opacity-40"
            >
              Export JSON
            </button>
            <button
              type="button"
              onClick={exportCsv}
              disabled={!rows.length || running}
              className="px-3 py-2 text-xs bg-slate-100 text-slate-700 rounded-lg hover:bg-slate-200 disabled:opacity-40"
            >
              Export CSV
            </button>
            {running && (
              <button
                type="button"
                onClick={cancelBenchmark}
                className="px-4 py-2 text-xs bg-red-600 text-white rounded-lg hover:bg-red-700"
              >
                Cancel
              </button>
            )}
            <button
              type="button"
              onClick={runBenchmark}
              disabled={running}
              className="px-4 py-2 text-xs bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-40"
            >
              {running ? 'Running...' : 'Run Benchmark'}
            </button>
          </div>
        </div>
      </div>

      {savedRun && rows.length > 0 && !running && (
        <p className="text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2 flex flex-wrap items-center gap-2">
          Restored last benchmark run from this browser.{' '}
          <button
            type="button"
            onClick={clearSavedRun}
            className="text-indigo-600 hover:underline"
          >
            Clear saved run
          </button>
        </p>
      )}

      {error && (
        <div className="bg-red-50 border border-red-200 rounded-lg px-4 py-3 text-sm text-red-700">
          {error}
        </div>
      )}

      {summary && (
        <div className="grid grid-cols-3 gap-4">
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <p className="text-xs text-slate-500">Success Ratio</p>
            <p className="text-xl font-semibold text-slate-900">
              {summary.successRatio.toFixed(1)}%
            </p>
            <p className="text-xs text-slate-400">{summary.successCount}/{summary.count} successful</p>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <p className="text-xs text-slate-500">Latency</p>
            <p className="text-sm text-slate-900">Avg: {formatMs(summary.avgTotalMs)}</p>
            <p className="text-sm text-slate-900">P50: {formatMs(summary.p50TotalMs)}</p>
            <p className="text-sm text-slate-900">P95: {formatMs(summary.p95TotalMs)}</p>
          </div>
          <div className="bg-white border border-slate-200 rounded-xl p-4">
            <p className="text-xs text-slate-500">Quality Signal</p>
            <p className="text-sm text-slate-900">Avg rerank: {formatMs(summary.avgRerankMs)}</p>
            <p className="text-sm text-slate-900">Avg top score: {summary.avgTopScore.toFixed(4)}</p>
          </div>
        </div>
      )}

      {rows.length > 0 && (
        <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
          <div className="px-4 py-3 border-b border-slate-100">
            <p className="text-sm font-semibold text-slate-800">Benchmark Results</p>
            {meta && (
              <p className="text-xs text-slate-400">
                Started {new Date(meta.startedAt).toLocaleString()} · Profile {meta.profile} · Runs{' '}
                {meta.runCount}
              </p>
            )}
          </div>
          <div className="overflow-x-auto">
            <table className="w-full text-sm">
              <thead className="bg-slate-50 text-slate-500 text-xs uppercase">
                <tr>
                  <th className="text-left px-3 py-2">Profile</th>
                  <th className="text-left px-3 py-2">Run</th>
                  <th className="text-left px-3 py-2">Query</th>
                  <th className="text-left px-3 py-2">Status</th>
                  <th className="text-right px-3 py-2">Total</th>
                  <th className="text-right px-3 py-2">Retrieval</th>
                  <th className="text-right px-3 py-2">Rerank</th>
                  <th className="text-right px-3 py-2">Top Score</th>
                  {includeGenerate && (
                    <th className="text-right px-3 py-2">Generate</th>
                  )}
                  <th className="text-center px-3 py-2">Quality</th>
                  <th className="text-left px-3 py-2">Error</th>
                </tr>
              </thead>
              <tbody>
                {rows.map((row, index) => (
                  <tr key={`${row.profile}-${row.runIndex}-${row.query}-${index}`} className="border-t border-slate-100">
                    <td className="px-3 py-2">{row.profile}</td>
                    <td className="px-3 py-2">{row.runIndex}</td>
                    <td className="px-3 py-2 max-w-[360px] truncate" title={row.query}>{row.query}</td>
                    <td className="px-3 py-2">
                      <span className={`text-xs px-2 py-1 rounded ${statusBadgeClass(row.status)}`}>
                        {row.status}
                      </span>
                    </td>
                    <td className="px-3 py-2 text-right">{formatMs(row.totalMs)}</td>
                    <td className="px-3 py-2 text-right">{formatMs(row.retrievalMs)}</td>
                    <td className="px-3 py-2 text-right">{formatMs(row.rerankMs)}</td>
                    <td className="px-3 py-2 text-right">{Number(row.topScore || 0).toFixed(4)}</td>
                    {includeGenerate && (
                      <td className="px-3 py-2 text-right">
                        {row.generateElapsedMs ? formatMs(row.generateElapsedMs) : '—'}
                      </td>
                    )}
                    <td className="px-3 py-2 text-center">
                      <div className="inline-flex gap-1">
                        <button
                          type="button"
                          onClick={() => setRowQuality(index, 'pass')}
                          className={`text-xs px-2 py-0.5 rounded ${
                            row.quality === 'pass'
                              ? 'bg-green-100 text-green-800'
                              : 'bg-slate-100 text-slate-600 hover:bg-green-50'
                          }`}
                          aria-label="Mark pass"
                        >
                          Pass
                        </button>
                        <button
                          type="button"
                          onClick={() => setRowQuality(index, 'fail')}
                          className={`text-xs px-2 py-0.5 rounded ${
                            row.quality === 'fail'
                              ? 'bg-red-100 text-red-800'
                              : 'bg-slate-100 text-slate-600 hover:bg-red-50'
                          }`}
                          aria-label="Mark fail"
                        >
                          Fail
                        </button>
                      </div>
                    </td>
                    <td className="px-3 py-2 max-w-[200px] truncate text-red-600 text-xs" title={row.error}>
                      {row.error || ''}
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
    </div>
  )
}
