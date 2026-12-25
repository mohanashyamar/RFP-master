import { useState } from 'react'
import PropTypes from 'prop-types'
import { FaithfulnessBadge } from '../../components/eval/FaithfulnessBadge'

const fmtPct = (v) => `${Math.round((Number(v) || 0) * 100)}%`
const fmtMs = (v) => `${Math.round(Number(v) || 0)} ms`

const fmtDelta = (val, { isMs = false, invertGood = false } = {}) => {
  if (typeof val !== 'number' || Number.isNaN(val)) return null
  if (Math.abs(val) < 0.0005) return { text: '0.0%', tone: 'text-slate-500' }
  const sign = val > 0 ? '+' : ''
  const text = isMs ? `${sign}${val.toFixed(1)} ms` : `${sign}${(val * 100).toFixed(1)}%`
  const good = invertGood ? val < 0 : val > 0
  return { text, tone: good ? 'text-emerald-700' : 'text-rose-700' }
}

function KpiCard({ label, value, delta, deltaOpts }) {
  const d = fmtDelta(delta, deltaOpts)
  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4">
      <p className="text-xs font-medium text-slate-500">{label}</p>
      <div className="mt-1 flex items-baseline justify-between gap-2">
        <p className="text-xl font-semibold text-slate-900">{value}</p>
        {d ? (
          <span className={`text-xs font-medium ${d.tone}`} title="Delta vs previous run">
            {d.text}
          </span>
        ) : null}
      </div>
    </div>
  )
}

KpiCard.propTypes = {
  label: PropTypes.string.isRequired,
  value: PropTypes.string.isRequired,
  delta: PropTypes.number,
  deltaOpts: PropTypes.object,
}

export function EvalRunSummary({ run }) {
  const [openItems, setOpenItems] = useState({})

  if (!run) {
    return (
      <div className="rounded-xl border border-dashed border-slate-300 bg-white p-6 text-sm text-slate-600">
        Select a dataset and click <strong>Run evaluation</strong> to measure retrieval quality, faithfulness, and latency.
      </div>
    )
  }

  const m = run.metrics || {}
  const delta = run.regression_delta || null
  const gate = run.gate || {}
  const items = Array.isArray(run.items) ? run.items : []

  const toggleItem = (id) =>
    setOpenItems((prev) => ({ ...prev, [id]: !prev[id] }))

  return (
    <div className="space-y-4" data-testid="eval-run-summary">
      <div className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-slate-200 bg-white px-4 py-3">
        <div className="space-y-0.5">
          <p className="text-sm font-semibold text-slate-900">
            Run <span className="font-mono text-xs text-slate-600">{run.run_id}</span>
          </p>
          <p className="text-xs text-slate-500">
            {run.item_count} questions · top_k={run.top_k} · Hit@K {fmtPct(m.hit_at_k)} · Citation precision {fmtPct(m.citation_precision)}
          </p>
        </div>
        <div className="flex items-center gap-2">
          {delta?.regressed ? (
            <span className="rounded-full bg-rose-100 px-2.5 py-1 text-xs font-semibold text-rose-800">
              Regression detected
            </span>
          ) : null}
          <span
            className={`rounded-full px-2.5 py-1 text-xs font-semibold ${
              gate.passed
                ? 'bg-emerald-100 text-emerald-800'
                : 'bg-rose-100 text-rose-800'
            }`}
          >
            {gate.passed ? 'Gate passed' : 'Gate failed'}
          </span>
        </div>
      </div>

      <div className="grid grid-cols-2 gap-3 sm:grid-cols-3 lg:grid-cols-5">
        <KpiCard label="Recall@K" value={fmtPct(m.recall_at_k)} delta={delta?.recall_at_k_delta} />
        <KpiCard label="MRR" value={fmtPct(m.mrr)} delta={delta?.mrr_delta} />
        <KpiCard label="nDCG@K" value={fmtPct(m.ndcg_at_k)} delta={delta?.ndcg_at_k_delta} />
        <KpiCard label="Faithfulness" value={fmtPct(m.faithfulness_score)} delta={delta?.faithfulness_delta} />
        <KpiCard
          label="p95 Latency"
          value={fmtMs(m.latency_p95_ms)}
          delta={delta?.latency_p95_ms_delta}
          deltaOpts={{ isMs: true, invertGood: true }}
        />
      </div>

      {items.length > 0 ? (
        <div className="rounded-xl border border-slate-200 bg-white overflow-hidden">
          <div className="border-b border-slate-200 px-4 py-2.5 bg-slate-50 flex items-center justify-between">
            <h3 className="text-xs font-semibold uppercase tracking-wide text-slate-600">
              Per-question diagnostics ({items.length})
            </h3>
            <span className="text-xs text-slate-500">
              Pass rate: {fmtPct(m.pass_rate)} · p50: {fmtMs(m.latency_p50_ms)}
            </span>
          </div>
          <ul className="divide-y divide-slate-100">
            {items.map((item) => {
              const isOpen = Boolean(openItems[item.item_id])
              return (
                <li key={item.item_id} className="p-4 space-y-2">
                  <div className="flex flex-wrap items-start justify-between gap-2">
                    <div className="space-y-1 min-w-0 flex-1">
                      <div className="flex items-center gap-2">
                        <span
                          className={`rounded px-1.5 py-0.5 text-[11px] font-semibold ${
                            item.passed
                              ? 'bg-emerald-100 text-emerald-800'
                              : 'bg-rose-100 text-rose-800'
                          }`}
                        >
                          {item.passed ? 'PASS' : 'FAIL'}
                        </span>
                        <p className="text-sm font-medium text-slate-900">{item.question}</p>
                      </div>
                      <p className="text-xs text-slate-500">
                        Recall {fmtPct(item.recall_at_k)} · MRR {fmtPct(item.mrr)} · nDCG {fmtPct(item.ndcg_at_k)} · {fmtMs(item.latency_ms)}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => toggleItem(item.item_id)}
                      aria-expanded={isOpen}
                      className="text-xs font-medium text-indigo-700 hover:underline shrink-0"
                    >
                      {isOpen ? 'Hide details' : 'Details'}
                    </button>
                  </div>
                  {isOpen ? (
                    <div className="space-y-2.5 pt-2 border-t border-slate-100 text-xs">
                      <div className="grid gap-2 sm:grid-cols-2">
                        <div>
                          <p className="font-medium text-slate-700">Expected sources</p>
                          <p className="text-slate-600">
                            {(item.expected_sources || []).length > 0
                              ? item.expected_sources.join(', ')
                              : 'None specified'}
                          </p>
                        </div>
                        <div>
                          <p className="font-medium text-slate-700">Retrieved sources</p>
                          <p className="text-slate-600">
                            {(item.retrieved_sources || []).length > 0
                              ? item.retrieved_sources.join(', ')
                              : 'No passages retrieved'}
                          </p>
                        </div>
                      </div>
                      {item.synthesized_answer ? (
                        <div>
                          <p className="font-medium text-slate-700">Synthesized answer</p>
                          <p className="mt-0.5 rounded bg-slate-50 p-2 text-slate-800 whitespace-pre-wrap">
                            {item.synthesized_answer}
                          </p>
                        </div>
                      ) : null}
                      <FaithfulnessBadge faithfulness={item.faithfulness} compact />
                    </div>
                  ) : null}
                </li>
              )
            })}
          </ul>
        </div>
      ) : null}
    </div>
  )
}

EvalRunSummary.propTypes = {
  run: PropTypes.object,
}
