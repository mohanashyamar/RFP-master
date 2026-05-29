import PropTypes from 'prop-types'
import { showDevInference } from '../../lib/product-mode'
import { isCloudStack, localStackLabel, cloudStackLabel, activeIndexHint, productDeploymentSummary } from './inference-stack'

export function InferenceStackBanner({ cfg, className = '', forceDev = false }) {
  if (!cfg || Object.keys(cfg).length === 0) return null
  const dev = forceDev || showDevInference
  const cloudOn = isCloudStack(cfg)

  if (!dev) {
    const summary = productDeploymentSummary(cfg)
    return (
      <div className={`rounded-xl border border-slate-200 bg-slate-50 px-4 py-3 ${className}`}>
        <p className="text-[10px] font-semibold uppercase tracking-wide text-slate-500">
          Deployment
        </p>
        <p className="text-sm font-semibold text-slate-900 mt-0.5">{summary.title}</p>
        <p className="text-xs text-slate-600 mt-0.5">{summary.detail}</p>
      </div>
    )
  }

  const label = cloudOn ? cloudStackLabel(cfg) : localStackLabel(cfg)
  const indexHint = activeIndexHint(cfg)
  const boxClass = cloudOn
    ? 'bg-sky-50 border-sky-200 text-sky-900'
    : 'bg-emerald-50 border-emerald-200 text-emerald-900'

  return (
    <div className={`rounded-xl border px-4 py-3 flex flex-wrap items-center justify-between gap-2 ${boxClass} ${className}`}>
      <div>
        <p className="text-[10px] font-semibold uppercase tracking-wide opacity-80">
          {cloudOn ? 'Cloud stack' : 'Local stack'}
        </p>
        <p className="text-sm font-semibold mt-0.5">{label}</p>
        <p className="text-[11px] font-mono mt-1 opacity-75">{indexHint}</p>
      </div>
    </div>
  )
}

InferenceStackBanner.propTypes = {
  cfg: PropTypes.object,
  className: PropTypes.string,
  forceDev: PropTypes.bool,
}
