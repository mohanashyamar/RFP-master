/** Cross-tab bench events (playground ingest → dashboard refresh). */

export const BENCH_INGEST_DONE_EVENT = 'bench-ingest-done'

export function emitBenchIngestDone() {
  globalThis.dispatchEvent(new CustomEvent(BENCH_INGEST_DONE_EVENT))
}
