import { describe, it, expect, vi, beforeEach, afterEach } from 'vitest'
import { render, screen, fireEvent, cleanup } from '@testing-library/react'
import '@testing-library/jest-dom/vitest'
import { CitationPreviewDrawer } from './CitationPreviewDrawer'

vi.mock('../../lib/api-client', () => ({
  requestJson: vi.fn().mockResolvedValue({
    doc_type: 'pdf',
    page: 1,
    page_count: 2,
    width: 612,
    height: 792,
    has_image_preview: false,
    text: 'Zero-trust encryption protects all tenant knowledge bases.',
    blocks: [],
  }),
  fetchWithAuthRetry: vi.fn().mockResolvedValue({ ok: false }),
}))

describe('CitationPreviewDrawer', () => {
  beforeEach(() => {
    vi.clearAllMocks()
  })

  afterEach(() => {
    cleanup()
  })

  it('does not render when closed', () => {
    render(
      <CitationPreviewDrawer
        open={false}
        onClose={vi.fn()}
        citation={{ source: 'report.pdf', page: 1 }}
      />,
    )
    expect(screen.queryByRole('dialog')).toBeNull()
  })

  it('renders document title, page badge, score, excerpt, and normalized bbox overlays', () => {
    const citation = {
      source: 'security_report.pdf',
      doc_type: 'PDF',
      page: 1,
      rerank_score: 0.942,
      section_heading: 'Quarterly Security Architecture Report',
      document: 'Zero-trust encryption protects all tenant knowledge bases.',
      bboxes: [
        { page: 1, x0: 0.1, y0: 0.2, x1: 0.85, y1: 0.35 },
        { page: 1, x0: 0.1, y0: 0.5, x1: 0.9, y1: 0.7 },
        { page: 2, x0: 0.2, y0: 0.1, x1: 0.7, y1: 0.2 },
      ],
    }

    render(
      <CitationPreviewDrawer
        open
        onClose={vi.fn()}
        citation={citation}
        projectId="proj-1"
      />,
    )

    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(screen.getByText('security_report.pdf')).toBeInTheDocument()
    expect(screen.getByTestId('citation-page-badge')).toHaveTextContent('Page 1')
    expect(screen.getByTestId('citation-score-badge')).toHaveTextContent('score 0.942')
    expect(screen.getByTestId('citation-excerpt')).toHaveTextContent(
      'Zero-trust encryption protects all tenant knowledge bases.',
    )

    // Only the 2 bboxes on page 1 should render on page 1
    const overlays = screen.getAllByTestId('citation-bbox-overlay')
    expect(overlays).toHaveLength(2)
    expect(overlays[0].style.left).toBe('10%')
    expect(overlays[0].style.top).toBe('20%')
    expect(overlays[0].style.width).toBe('75%')
    expect(overlays[0].style.height).toBe('15%')
  })

  it('closes on Escape key and Close button click', () => {
    const onClose = vi.fn()
    render(
      <CitationPreviewDrawer
        open
        onClose={onClose}
        citation={{
          source: 'security_report.pdf',
          page: 1,
          bboxes: [{ page: 1, x0: 0.1, y0: 0.1, x1: 0.5, y1: 0.2 }],
        }}
      />,
    )

    fireEvent.keyDown(window, { key: 'Escape' })
    expect(onClose).toHaveBeenCalledTimes(1)

    fireEvent.click(screen.getByRole('button', { name: /close citation preview/i }))
    expect(onClose).toHaveBeenCalledTimes(2)
  })

  it('renders graceful non-PDF fallback when document is not a PDF', () => {
    render(
      <CitationPreviewDrawer
        open
        onClose={vi.fn()}
        citation={{
          source: 'handbook.md',
          doc_type: 'MD',
          page: 1,
          document: 'Follow the onboarding checklist.',
          bboxes: [],
        }}
      />,
    )

    expect(screen.getByTestId('citation-non-pdf-fallback')).toBeInTheDocument()
    expect(screen.queryByTestId('citation-bbox-overlay')).toBeNull()
    expect(screen.getByTestId('citation-excerpt')).toHaveTextContent(
      'Follow the onboarding checklist.',
    )
  })
})
