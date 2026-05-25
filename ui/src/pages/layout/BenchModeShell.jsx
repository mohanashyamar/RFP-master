import PropTypes from 'prop-types'
/** Banner for internal optimization / bench tabs (backend and framework teams). */

export function BenchModeShell({ children, isCloudStack = false }) {
  return (
    <>
      {children}
      {!isCloudStack && (
        <div className="max-w-4xl mx-auto px-6 pb-2">
          <div
            role="status"
            className="rounded-lg border border-slate-300 bg-slate-100 px-4 py-3 text-xs text-slate-800 leading-relaxed"
          >
            <p className="font-semibold text-slate-900">Optimization bench (internal playground)</p>
            <p className="mt-1 text-slate-700">
              Experiments use an isolated index at <code className="text-xs">vector_db/_bench</code>.
              Try model combinations in <strong>Model lab</strong>; production libraries are managed in the
              product UI (<strong>Libraries → Operate</strong> on port 3000).
            </p>
          </div>
        </div>
      )}
    </>
  )
}

BenchModeShell.propTypes = {
  children: PropTypes.node,
  isCloudStack: PropTypes.bool,
}
