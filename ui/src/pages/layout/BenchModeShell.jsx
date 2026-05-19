/** Banner for internal optimization / bench tabs (backend and framework teams). */

export function BenchModeShell({ children }) {
  return (
    <>
      <div className="max-w-4xl mx-auto px-6 pb-2">
        <div
          role="status"
          className="rounded-lg border border-slate-300 bg-slate-100 px-4 py-3 text-xs text-slate-800 leading-relaxed"
        >
          <p className="font-semibold text-slate-900">Optimization bench (internal)</p>
          <p className="mt-1 text-slate-700">
            Settings, search, and benchmark tools are for the backend team to tune retrieval configuration.
            Enterprise users should use <strong>RAG Studio</strong> only.
          </p>
        </div>
      </div>
      {children}
    </>
  )
}
