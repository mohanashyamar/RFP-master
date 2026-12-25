import { useId, useState } from 'react'
import PropTypes from 'prop-types'

const ACTION_STYLES = {
  plan: { label: 'Plan', cls: 'bg-slate-100 text-slate-700 border-slate-200' },
  retrieve: { label: 'Retrieve', cls: 'bg-indigo-50 text-indigo-700 border-indigo-200' },
  compare: { label: 'Compare', cls: 'bg-sky-50 text-sky-700 border-sky-200' },
  drill_down: { label: 'Drill-down', cls: 'bg-violet-50 text-violet-700 border-violet-200' },
  evaluate: { label: 'Evaluate', cls: 'bg-emerald-50 text-emerald-700 border-emerald-200' },
  self_correct: { label: 'Self-correct', cls: 'bg-amber-50 text-amber-800 border-amber-200' },
}

const formatPct = (value) => {
  const num = Number(value)
  if (!Number.isFinite(num)) return '0%'
  return `${Math.round(Math.max(0, Math.min(1, num)) * 100)}%`
}

const formatMs = (value) => {
  const num = Number(value)
  if (!Number.isFinite(num)) return '0 ms'
  if (num >= 1000) return `${(num / 1000).toFixed(2)} s`
  return `${Math.round(num)} ms`
}

export function AgenticTracePanel({ trace, defaultOpen = false }) {
  const [expanded, setExpanded] = useState(Boolean(defaultOpen))
  const timelineId = useId()

  if (!trace || !Array.isArray(trace.steps) || trace.steps.length === 0) {
    return null
  }

  const hopCount = trace.steps.filter((s) =>
    ['retrieve', 'compare', 'drill_down', 'self_correct'].includes(s.action),
  ).length

  return (
    <section
      aria-label="Agentic retrieval trace"
      className="rounded-lg border border-indigo-200/80 bg-white/90 px-3 py-2.5 text-xs text-slate-700 space-y-2"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="inline-flex items-center rounded-full bg-indigo-100 px-2 py-0.5 font-semibold text-indigo-800">
            Agentic Multi-Hop
          </span>
          <span className="text-slate-600">
            {hopCount} retrieval {hopCount === 1 ? 'hop' : 'hops'} · {trace.steps.length} steps
          </span>
          <span className="text-slate-500">
            Coverage: {formatPct(trace.initial_coverage)} → {formatPct(trace.final_coverage)}
          </span>
          <span className="text-slate-500">
            {formatMs(trace.total_duration_ms)}
          </span>
          {trace.self_corrected ? (
            <span className="inline-flex items-center rounded-full border border-amber-300 bg-amber-50 px-2 py-0.5 font-medium text-amber-800">
              Self-corrected
            </span>
          ) : null}
        </div>
        <button
          type="button"
          onClick={() => setExpanded((prev) => !prev)}
          aria-expanded={expanded}
          aria-controls={timelineId}
          className="font-medium text-indigo-700 hover:text-indigo-900 hover:underline focus:outline-none focus:ring-2 focus:ring-indigo-400 rounded px-1"
        >
          {expanded ? 'Hide reasoning trace' : `Inspect reasoning trace (${trace.steps.length})`}
        </button>
      </div>

      {expanded ? (
        <ol
          id={timelineId}
          className="relative border-l-2 border-indigo-100 pl-4 ml-1 space-y-2.5 pt-1"
        >
          {trace.steps.map((step) => {
            const style = ACTION_STYLES[step.action] || ACTION_STYLES.retrieve
            const sources = Array.isArray(step.sources) ? step.sources : []
            return (
              <li key={`${step.step_index}-${step.action}`} className="relative">
                <span
                  aria-hidden="true"
                  className="absolute -left-[21px] top-1.5 h-2.5 w-2.5 rounded-full border-2 border-white bg-indigo-400"
                />
                <div className="rounded-md border border-slate-200 bg-slate-50/70 p-2.5 space-y-1">
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="font-semibold text-slate-500">#{step.step_index}</span>
                      <span
                        className={`inline-flex items-center rounded border px-1.5 py-0.5 text-[11px] font-medium ${style.cls}`}
                      >
                        {style.label}
                      </span>
                      <code className="rounded bg-slate-200/70 px-1.5 py-0.5 text-[11px] text-slate-700">
                        {step.tool_name}
                      </code>
                    </div>
                    <div className="flex items-center gap-2 text-[11px] text-slate-500">
                      <span>{step.hits_count} {step.hits_count === 1 ? 'hit' : 'hits'}</span>
                      <span>Coverage {formatPct(step.coverage_score)}</span>
                      <span>{formatMs(step.duration_ms)}</span>
                    </div>
                  </div>
                  <p className="text-slate-800 font-medium break-words">{step.query}</p>
                  {step.rationale ? (
                    <p className="text-slate-600">{step.rationale}</p>
                  ) : null}
                  {sources.length > 0 ? (
                    <div className="flex flex-wrap gap-1 pt-0.5">
                      {sources.map((src) => (
                        <span
                          key={src}
                          className="rounded bg-white border border-slate-200 px-1.5 py-0.5 text-[11px] text-slate-600"
                        >
                          {src}
                        </span>
                      ))}
                    </div>
                  ) : null}
                </div>
              </li>
            )
          })}
        </ol>
      ) : null}
    </section>
  )
}

AgenticTracePanel.propTypes = {
  trace: PropTypes.shape({
    mode: PropTypes.string,
    self_corrected: PropTypes.bool,
    total_steps: PropTypes.number,
    total_duration_ms: PropTypes.number,
    initial_coverage: PropTypes.number,
    final_coverage: PropTypes.number,
    sub_queries: PropTypes.arrayOf(PropTypes.string),
    steps: PropTypes.arrayOf(
      PropTypes.shape({
        step_index: PropTypes.number.isRequired,
        action: PropTypes.string.isRequired,
        query: PropTypes.string.isRequired,
        tool_name: PropTypes.string.isRequired,
        hits_count: PropTypes.number,
        coverage_score: PropTypes.number,
        duration_ms: PropTypes.number,
        rationale: PropTypes.string,
        sources: PropTypes.arrayOf(PropTypes.string),
      }),
    ),
  }),
  defaultOpen: PropTypes.bool,
}
