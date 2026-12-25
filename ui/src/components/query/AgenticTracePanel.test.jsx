import { cleanup, render, screen, fireEvent } from '@testing-library/react'
import { afterEach, describe, expect, it } from 'vitest'
import { AgenticTracePanel } from './AgenticTracePanel'

const SAMPLE_TRACE = {
  mode: 'deterministic_planner',
  self_corrected: true,
  total_steps: 4,
  total_duration_ms: 42.5,
  initial_coverage: 0.5,
  final_coverage: 0.92,
  sub_queries: ['Compare Orion and Nebula', 'Nebula encryption KMS'],
  steps: [
    {
      step_index: 1,
      action: 'plan',
      query: 'Compare Orion and Nebula encryption',
      tool_name: 'planner',
      hits_count: 1,
      coverage_score: 0.0,
      duration_ms: 1.2,
      rationale: 'Planned 1 retrieval hop(s) via deterministic_planner.',
      sources: [],
    },
    {
      step_index: 2,
      action: 'compare',
      query: 'Compare Orion and Nebula',
      tool_name: 'compare_entities',
      hits_count: 2,
      coverage_score: 0.5,
      duration_ms: 18.4,
      rationale: "Parallel dual-entity retrieval for 'Orion' vs 'Nebula'.",
      sources: ['orion_spec.md'],
    },
    {
      step_index: 3,
      action: 'evaluate',
      query: 'Compare Orion and Nebula encryption',
      tool_name: 'evaluator',
      hits_count: 2,
      coverage_score: 0.5,
      duration_ms: 4.1,
      rationale: 'Evidence coverage=0.50, faithfulness=0.80 (threshold=0.65).',
      sources: ['orion_spec.md'],
    },
    {
      step_index: 4,
      action: 'self_correct',
      query: 'Nebula encryption KMS',
      tool_name: 'search_passages',
      hits_count: 2,
      coverage_score: 0.92,
      duration_ms: 18.8,
      rationale: 'Self-correction targeting missing evidence terms: Nebula, encryption.',
      sources: ['nebula_spec.md'],
    },
  ],
}

describe('AgenticTracePanel', () => {
  afterEach(() => {
    cleanup()
  })

  it('returns null when trace is absent or empty', () => {
    const { container } = render(<AgenticTracePanel trace={null} />)
    expect(container.firstChild).toBeNull()

    const { container: emptyContainer } = render(<AgenticTracePanel trace={{ steps: [] }} />)
    expect(emptyContainer.firstChild).toBeNull()
  })

  it('renders summary badges and toggles collapsible multi-hop timeline', () => {
    render(<AgenticTracePanel trace={SAMPLE_TRACE} />)

    expect(screen.getByText('Agentic Multi-Hop')).toBeInTheDocument()
    expect(screen.getByText('2 retrieval hops · 4 steps')).toBeInTheDocument()
    expect(screen.getByText('Coverage: 50% → 92%')).toBeInTheDocument()
    expect(screen.getByText('Self-corrected')).toBeInTheDocument()
    expect(screen.queryByText('compare_entities')).not.toBeInTheDocument()

    const toggle = screen.getByRole('button', { name: 'Inspect reasoning trace (4)' })
    expect(toggle).toHaveAttribute('aria-expanded', 'false')
    fireEvent.click(toggle)

    expect(toggle).toHaveAttribute('aria-expanded', 'true')
    expect(screen.getByText('compare_entities')).toBeInTheDocument()
    expect(screen.getByText('search_passages')).toBeInTheDocument()
    expect(screen.getByText('Nebula encryption KMS')).toBeInTheDocument()
    expect(screen.getByText('nebula_spec.md')).toBeInTheDocument()
  })

  it('omits Self-corrected badge when self_corrected is false', () => {
    render(
      <AgenticTracePanel
        trace={{ ...SAMPLE_TRACE, self_corrected: false, steps: SAMPLE_TRACE.steps.slice(0, 2) }}
        defaultOpen
      />,
    )
    expect(screen.queryByText('Self-corrected')).not.toBeInTheDocument()
    expect(screen.getByText('compare_entities')).toBeInTheDocument()
  })
})
