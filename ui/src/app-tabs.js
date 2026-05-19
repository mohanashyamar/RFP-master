/** Tab sets for the bench shell. RAG Studio is the enterprise surface; bench tabs are internal. */

export const STUDIO_TAB = { id: 'studio', label: 'RAG Studio' }

export const BENCH_TABS = [
  { id: 'settings', label: 'Settings' },
  { id: 'kb', label: 'Knowledge Base' },
  { id: 'search', label: 'Search & Generate' },
  { id: 'benchmark', label: 'Benchmark' },
  { id: 'dashboard', label: 'Dashboard' },
]

export const CLOUD_BENCH_TABS = [
  { id: 'settings', label: 'Settings' },
  { id: 'search', label: 'Search (cloud)' },
  { id: 'kb', label: 'Knowledge Base (cloud)' },
  { id: 'benchmark', label: 'Benchmark' },
  { id: 'dashboard', label: 'Dashboard' },
]

export const BENCH_TAB_IDS = new Set(BENCH_TABS.map((t) => t.id))
