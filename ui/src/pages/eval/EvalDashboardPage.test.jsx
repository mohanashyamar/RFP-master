import { render, screen, fireEvent } from '@testing-library/react'
import { describe, expect, it, vi } from 'vitest'
import { EvalRunSummary } from './EvalRunSummary'
import { EvalDatasetEditor, parseBulkGoldenItems } from './EvalDatasetEditor'

describe('parseBulkGoldenItems', () => {
  it('parses JSON array and CSV bulk imports accurately', () => {
    const jsonItems = parseBulkGoldenItems(
      JSON.stringify([
        { question: 'What is the SLA?', expected_answer: '99.5%', expected_sources: ['sla.pdf'] },
      ]),
    )
    expect(jsonItems).toHaveLength(1)
    expect(jsonItems[0].expected_sources).toEqual(['sla.pdf'])

    const csvItems = parseBulkGoldenItems(
      'question,expected_answer,expected_sources\nWhat is MFA?,TOTP MFA,sec.md;auth.md',
    )
    expect(csvItems).toHaveLength(1)
    expect(csvItems[0].question).toBe('What is MFA?')
    expect(csvItems[0].expected_sources).toEqual(['sec.md', 'auth.md'])
  })
})

describe('EvalRunSummary', () => {
  it('renders KPI cards, regression deltas, gate status, and expandable per-item diagnostics', () => {
    const run = {
      run_id: 'grun_123456',
      top_k: 5,
      item_count: 1,
      metrics: {
        hit_at_k: 1.0,
        recall_at_k: 0.85,
        mrr: 0.75,
        ndcg_at_k: 0.8,
        faithfulness_score: 0.92,
        citation_precision: 0.9,
        pass_rate: 1.0,
        latency_p50_ms: 42,
        latency_p95_ms: 88,
      },
      gate: { min_recall: 0.5, min_faithfulness: 0.6, passed: true },
      regression_delta: {
        previous_run_id: 'grun_000001',
        recall_at_k_delta: 0.05,
        mrr_delta: 0.02,
        ndcg_at_k_delta: 0.03,
        faithfulness_delta: 0.04,
        latency_p95_ms_delta: -12.0,
        regressed: false,
      },
      items: [
        {
          item_id: 'gi_1',
          question: 'What is our uptime SLA?',
          expected_sources: ['sla_policy.md'],
          retrieved_sources: ['sla_policy.md'],
          matched_sources: ['sla_policy.md'],
          recall_at_k: 1.0,
          mrr: 1.0,
          ndcg_at_k: 1.0,
          latency_ms: 42,
          passed: true,
          synthesized_answer: 'Acme Cloud guarantees 99.5% uptime SLA.',
          faithfulness: {
            score: 0.96,
            hallucination_risk: 'low',
            abstention_recommended: false,
            claims: [],
          },
        },
      ],
    }

    render(<EvalRunSummary run={run} />)

    expect(screen.getByText('Gate passed')).toBeInTheDocument()
    expect(screen.getByText('85%')).toBeInTheDocument()
    expect(screen.getByText('+5.0%')).toBeInTheDocument()
    expect(screen.getByText('92%')).toBeInTheDocument()
    expect(screen.getByText('88 ms')).toBeInTheDocument()
    expect(screen.getByText('-12.0 ms')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Details' }))
    expect(screen.getByText('Acme Cloud guarantees 99.5% uptime SLA.')).toBeInTheDocument()
    expect(screen.getByText('Groundedness: 96%')).toBeInTheDocument()
  })
})

describe('EvalDatasetEditor', () => {
  it('submits new Q&A items cleanly', async () => {
    const onAddItems = vi.fn().mockResolvedValue(undefined)
    const onDeleteItem = vi.fn()
    render(
      <EvalDatasetEditor
        dataset={{ dataset_id: 'gds_1', name: 'Core Eval', items: [] }}
        busy={false}
        onAddItems={onAddItems}
        onDeleteItem={onDeleteItem}
      />,
    )

    fireEvent.change(screen.getByLabelText('Golden question'), {
      target: { value: 'How is data encrypted?' },
    })
    fireEvent.change(screen.getByLabelText('Expected sources'), {
      target: { value: 'security_controls.md' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Add' }))

    expect(onAddItems).toHaveBeenCalledWith([
      {
        question: 'How is data encrypted?',
        expected_answer: '',
        expected_sources: ['security_controls.md'],
        tags: [],
      },
    ])
  })
})
