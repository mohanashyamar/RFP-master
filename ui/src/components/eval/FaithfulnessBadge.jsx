import { useState } from 'react'
import PropTypes from 'prop-types'

const RISK_STYLES = {
  low: {
    pill: 'bg-emerald-50 text-emerald-800 border-emerald-200',
    dot: 'bg-emerald-500',
    label: 'Low risk',
  },
  medium: {
    pill: 'bg-amber-50 text-amber-800 border-amber-200',
    dot: 'bg-amber-500',
    label: 'Medium risk',
  },
  high: {
    pill: 'bg-rose-50 text-rose-800 border-rose-200',
    dot: 'bg-rose-500',
    label: 'High risk',
  },
}

const VERDICT_STYLES = {
  supported: {
    badge: 'bg-emerald-100 text-emerald-800',
    label: 'Supported',
  },
  partially_supported: {
    badge: 'bg-amber-100 text-amber-800',
    label: 'Partially supported',
  },
  unsupported: {
    badge: 'bg-rose-100 text-rose-800',
    label: 'Unsupported',
  },
}

export function FaithfulnessBadge({ faithfulness, compact = false }) {
  const [expanded, setExpanded] = useState(false)

  if (!faithfulness || typeof faithfulness.score !== 'number') {
    return null
  }

  const pct = Math.round(Math.max(0, Math.min(1, faithfulness.score)) * 100)
  const riskKey = RISK_STYLES[faithfulness.hallucination_risk] ? faithfulness.hallucination_risk : 'medium'
  const risk = RISK_STYLES[riskKey]
  const claims = Array.isArray(faithfulness.claims) ? faithfulness.claims : []
  const supportedCount = claims.filter((c) => c.verdict === 'supported').length

  return (
    <div
      className="rounded-lg border border-slate-200 bg-white/90 px-3 py-2 text-xs text-slate-700"
      data-testid="faithfulness-badge"
    >
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap items-center gap-2">
          <span className="font-semibold text-slate-800">
            Groundedness: {pct}%
          </span>
          <span
            className={`inline-flex items-center gap-1.5 rounded-full border px-2 py-0.5 font-medium ${risk.pill}`}
          >
            <span className={`h-1.5 w-1.5 rounded-full ${risk.dot}`} aria-hidden="true" />
            {risk.label}
          </span>
          {faithfulness.abstention_recommended ? (
            <span className="inline-flex items-center rounded-full bg-rose-100 px-2 py-0.5 font-medium text-rose-800">
              Review recommended
            </span>
          ) : null}
          {!compact && claims.length > 0 ? (
            <span className="text-slate-500">
              {supportedCount}/{claims.length} claims supported
            </span>
          ) : null}
        </div>
        {claims.length > 0 ? (
          <button
            type="button"
            onClick={() => setExpanded((prev) => !prev)}
            aria-expanded={expanded}
            className="text-xs font-medium text-indigo-700 hover:text-indigo-900 hover:underline"
          >
            {expanded ? 'Hide claims' : `Inspect claims (${claims.length})`}
          </button>
        ) : null}
      </div>

      {expanded && claims.length > 0 ? (
        <ul className="mt-2.5 space-y-2 border-t border-slate-100 pt-2.5" aria-label="Claim verification breakdown">
          {claims.map((claim, idx) => {
            const vStyle = VERDICT_STYLES[claim.verdict] || VERDICT_STYLES.unsupported
            const claimPct = Math.round(Math.max(0, Math.min(1, Number(claim.support_score) || 0)) * 100)
            return (
              <li
                key={`${idx}-${claim.text?.slice(0, 24) || 'claim'}`}
                className="rounded-md border border-slate-100 bg-slate-50/70 p-2 space-y-1"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <span className={`inline-flex rounded px-1.5 py-0.5 text-[11px] font-medium ${vStyle.badge}`}>
                    {vStyle.label} ({claimPct}%)
                  </span>
                  {claim.evidence_source ? (
                    <span className="text-[11px] text-slate-500 truncate max-w-[240px]">
                      Source: {claim.evidence_source}
                    </span>
                  ) : null}
                </div>
                <p className="text-xs text-slate-800 leading-snug">{claim.text}</p>
                {claim.evidence_quote ? (
                  <blockquote className="border-l-2 border-indigo-200 pl-2 text-[11px] italic text-slate-600">
                    “{claim.evidence_quote}”
                  </blockquote>
                ) : null}
              </li>
            )
          })}
        </ul>
      ) : null}
    </div>
  )
}

FaithfulnessBadge.propTypes = {
  faithfulness: PropTypes.shape({
    score: PropTypes.number,
    hallucination_risk: PropTypes.string,
    abstention_recommended: PropTypes.bool,
    backend: PropTypes.string,
    claims: PropTypes.arrayOf(
      PropTypes.shape({
        text: PropTypes.string,
        verdict: PropTypes.string,
        support_score: PropTypes.number,
        evidence_chunk_id: PropTypes.string,
        evidence_source: PropTypes.string,
        evidence_quote: PropTypes.string,
      }),
    ),
  }),
  compact: PropTypes.bool,
}
