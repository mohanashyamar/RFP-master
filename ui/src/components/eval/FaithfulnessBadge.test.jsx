import { render, screen, fireEvent } from '@testing-library/react'
import { describe, expect, it } from 'vitest'
import { FaithfulnessBadge } from './FaithfulnessBadge'

describe('FaithfulnessBadge', () => {
  it('renders groundedness percentage, risk pill, and expandable claims with quotes', () => {
    const faithfulness = {
      score: 0.91,
      hallucination_risk: 'low',
      abstention_recommended: false,
      backend: 'calibrated_claim_verifier',
      claims: [
        {
          text: 'Acme Cloud guarantees 99.5% uptime SLA.',
          verdict: 'supported',
          support_score: 0.95,
          evidence_chunk_id: 'c1',
          evidence_source: 'sla_policy.md',
          evidence_quote: 'Acme Cloud guarantees 99.5% uptime SLA across all production regions.',
        },
        {
          text: 'Support responds in 2 minutes.',
          verdict: 'unsupported',
          support_score: 0.18,
          evidence_chunk_id: 'c1',
          evidence_source: 'sla_policy.md',
          evidence_quote: 'Critical P1 incidents receive a 15-minute initial response time.',
        },
      ],
    }

    render(<FaithfulnessBadge faithfulness={faithfulness} />)

    expect(screen.getByText('Groundedness: 91%')).toBeInTheDocument()
    expect(screen.getByText('Low risk')).toBeInTheDocument()
    expect(screen.getByText('1/2 claims supported')).toBeInTheDocument()
    expect(screen.queryByText(/sla_policy.md/)).not.toBeInTheDocument()

    const toggle = screen.getByRole('button', { name: 'Inspect claims (2)' })
    fireEvent.click(toggle)

    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('Supported (95%)')).toBeInTheDocument()
    expect(screen.getByText('Unsupported (18%)')).toBeInTheDocument()
    expect(screen.getByText('Acme Cloud guarantees 99.5% uptime SLA.')).toBeInTheDocument()
    expect(screen.getByText(/15-minute initial response time/)).toBeInTheDocument()
  })

  it('shows high risk and review recommended badge when abstention is advised', () => {
    render(
      <FaithfulnessBadge
        faithfulness={{
          score: 0.22,
          hallucination_risk: 'high',
          abstention_recommended: true,
          claims: [],
        }}
      />,
    )
    expect(screen.getByText('Groundedness: 22%')).toBeInTheDocument()
    expect(screen.getByText('High risk')).toBeInTheDocument()
    expect(screen.getByText('Review recommended')).toBeInTheDocument()
  })
})
