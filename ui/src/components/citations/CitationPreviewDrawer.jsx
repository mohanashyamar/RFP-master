import { useEffect, useMemo, useState } from 'react'
import PropTypes from 'prop-types'
import { fetchWithAuthRetry, requestJson } from '../../lib/api-client'

const isPdfDocument = (citation, preview) => {
  const docType = String(preview?.doc_type || citation?.doc_type || '').toLowerCase()
  if (docType === 'pdf') return true
  const source = String(citation?.source || '').toLowerCase()
  return source.endsWith('.pdf')
}

const normalizeBBoxes = (raw) => {
  if (!Array.isArray(raw)) return []
  return raw
    .map((box) => {
      if (!box || typeof box !== 'object') return null
      const page = Number(box.page ?? 1)
      const x0 = Number(box.x0)
      const y0 = Number(box.y0)
      const x1 = Number(box.x1)
      const y1 = Number(box.y1)
      if (![x0, y0, x1, y1].every(Number.isFinite)) return null
      if (x1 <= x0 || y1 <= y0) return null
      return {
        page: Number.isFinite(page) && page >= 1 ? Math.trunc(page) : 1,
        x0: Math.max(0, Math.min(1, x0)),
        y0: Math.max(0, Math.min(1, y0)),
        x1: Math.max(0, Math.min(1, x1)),
        y1: Math.max(0, Math.min(1, y1)),
      }
    })
    .filter(Boolean)
}

const encodeDocPath = (docName) =>
  String(docName || '')
    .split('/')
    .map((part) => encodeURIComponent(part))
    .join('/')

export const CitationPreviewDrawer = ({
  open,
  onClose,
  citation,
  projectId = '',
  orgId = '',
}) => {
  const initialPage = useMemo(() => {
    const p = Number(citation?.page)
    return Number.isFinite(p) && p >= 1 ? Math.trunc(p) : 1
  }, [citation])

  const [activePage, setActivePage] = useState(initialPage)
  const [preview, setPreview] = useState(null)
  const [imageUrl, setImageUrl] = useState('')
  const [loading, setLoading] = useState(false)
  const [loadError, setLoadError] = useState('')

  const effectiveProjectId = String(citation?.project_id || projectId || '').trim()
  const docName = String(citation?.source || '').trim()
  const allBBoxes = useMemo(() => normalizeBBoxes(citation?.bboxes), [citation])
  const pageBBoxes = useMemo(
    () => allBBoxes.filter((box) => box.page === activePage),
    [allBBoxes, activePage],
  )

  useEffect(() => {
    setActivePage(initialPage)
  }, [initialPage, docName])

  useEffect(() => {
    if (!open) return undefined
    const handleKeyDown = (event) => {
      if (event.key === 'Escape') {
        event.preventDefault()
        onClose?.()
      }
    }
    window.addEventListener('keydown', handleKeyDown)
    return () => window.removeEventListener('keydown', handleKeyDown)
  }, [open, onClose])

  useEffect(() => {
    if (!open || !effectiveProjectId || !docName) {
      setPreview(null)
      setLoadError('')
      setLoading(false)
      return undefined
    }
    let cancelled = false
    const controller = new AbortController()
    const headers = orgId ? { 'X-Org-Id': orgId } : {}
    const path = `/api/projects/${encodeURIComponent(effectiveProjectId)}/documents/${encodeDocPath(docName)}/preview?page=${activePage}&format=json`

    setLoading(true)
    setLoadError('')
    requestJson(path, { headers, signal: controller.signal })
      .then((data) => {
        if (!cancelled) {
          setPreview(data)
        }
      })
      .catch((err) => {
        if (!cancelled && err?.name !== 'AbortError') {
          setPreview(null)
          setLoadError(err?.message || 'Unable to load document preview.')
        }
      })
      .finally(() => {
        if (!cancelled) setLoading(false)
      })

    return () => {
      cancelled = true
      controller.abort()
    }
  }, [open, effectiveProjectId, docName, activePage, orgId])

  useEffect(() => {
    if (!open || !preview?.has_image_preview || !preview?.preview_image_url) {
      setImageUrl('')
      return undefined
    }
    let cancelled = false
    let objectUrl = ''
    const controller = new AbortController()
    const headers = orgId ? { 'X-Org-Id': orgId } : {}

    fetchWithAuthRetry({
      url: preview.preview_image_url,
      init: { headers, signal: controller.signal },
      includeJson: false,
    })
      .then(async (res) => {
        if (!res.ok) return null
        return res.blob()
      })
      .then((blob) => {
        if (!cancelled && blob) {
          objectUrl = URL.createObjectURL(blob)
          setImageUrl(objectUrl)
        }
      })
      .catch(() => {
        if (!cancelled) setImageUrl('')
      })

    return () => {
      cancelled = true
      controller.abort()
      if (objectUrl) URL.revokeObjectURL(objectUrl)
    }
  }, [open, preview?.has_image_preview, preview?.preview_image_url, orgId])

  if (!open || !citation) return null

  const pdfDoc = isPdfDocument(citation, preview)
  const score = citation.rerank_score ?? citation.score
  const snippet = String(citation.document || citation.snippet || '').trim()
  const sectionHeading = String(citation.section_heading || '').trim()
  const pageCount = Number(preview?.page_count || 0)
  const pageWidth = Number(preview?.width || 612)
  const pageHeight = Number(preview?.height || 792)
  const aspectRatio =
    Number.isFinite(pageWidth) && Number.isFinite(pageHeight) && pageWidth > 0 && pageHeight > 0
      ? `${pageWidth} / ${pageHeight}`
      : '612 / 792'

  return (
    <div
      className="fixed inset-0 z-50 flex justify-end bg-slate-900/40 backdrop-blur-[1px]"
      onClick={(event) => {
        if (event.target === event.currentTarget) onClose?.()
      }}
      data-testid="citation-drawer-backdrop"
    >
      <aside
        role="dialog"
        aria-modal="true"
        aria-label={`Citation preview for ${docName || 'document'}`}
        className="relative flex h-full w-full max-w-2xl flex-col bg-white shadow-2xl border-l border-slate-200"
      >
        <header className="flex items-start justify-between gap-3 border-b border-slate-200 px-5 py-4">
          <div className="min-w-0 space-y-1.5">
            <h2 className="truncate text-base font-semibold text-slate-900" title={docName}>
              {docName || 'Document preview'}
            </h2>
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span
                className="rounded-full bg-indigo-50 px-2.5 py-0.5 font-medium text-indigo-700 ring-1 ring-indigo-200"
                data-testid="citation-page-badge"
              >
                {pageCount > 1 ? `Page ${activePage} of ${pageCount}` : `Page ${activePage}`}
              </span>
              {score != null && score !== '' && Number.isFinite(Number(score)) && (
                <span
                  className="rounded-full bg-emerald-50 px-2.5 py-0.5 font-medium text-emerald-700 ring-1 ring-emerald-200"
                  data-testid="citation-score-badge"
                >
                  score {Number(score).toFixed(3)}
                </span>
              )}
              {sectionHeading && (
                <span className="max-w-[260px] truncate rounded-full bg-slate-100 px-2.5 py-0.5 font-medium text-slate-700">
                  {sectionHeading}
                </span>
              )}
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            aria-label="Close citation preview"
            className="rounded-lg border border-slate-200 px-2.5 py-1 text-xs font-medium text-slate-600 hover:bg-slate-100 hover:text-slate-900"
          >
            Close
          </button>
        </header>

        <div className="flex-1 overflow-y-auto px-5 py-4 space-y-4">
          {snippet && (
            <section aria-label="Highlighted source excerpt" className="space-y-1.5">
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                Highlighted excerpt
              </p>
              <blockquote
                className="rounded-lg border border-amber-200 bg-amber-50/70 p-3 text-sm leading-relaxed text-slate-800 whitespace-pre-wrap"
                data-testid="citation-excerpt"
              >
                {snippet}
              </blockquote>
            </section>
          )}

          {pdfDoc && (imageUrl || pageBBoxes.length > 0) ? (
            <section aria-label="Page preview with bounding-box highlights" className="space-y-2">
              <div className="flex items-center justify-between gap-2">
                <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                  Page preview
                  {pageBBoxes.length > 0
                    ? ` (${pageBBoxes.length} highlight${pageBBoxes.length === 1 ? '' : 's'})`
                    : ''}
                </p>
                {pageCount > 1 && (
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      disabled={activePage <= 1}
                      onClick={() => setActivePage((p) => Math.max(1, p - 1))}
                      className="rounded border border-slate-200 px-2 py-0.5 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                    >
                      Prev
                    </button>
                    <button
                      type="button"
                      disabled={activePage >= pageCount}
                      onClick={() => setActivePage((p) => Math.min(pageCount, p + 1))}
                      className="rounded border border-slate-200 px-2 py-0.5 text-xs text-slate-700 hover:bg-slate-50 disabled:opacity-40"
                    >
                      Next
                    </button>
                  </div>
                )}
              </div>

              <div
                className="relative w-full overflow-hidden rounded-lg border border-slate-200 bg-slate-50 shadow-inner"
                style={{ aspectRatio }}
                data-testid="citation-page-canvas"
              >
                {imageUrl ? (
                  <img
                    src={imageUrl}
                    alt={`Page ${activePage} of ${docName}`}
                    className="h-full w-full object-contain select-none"
                  />
                ) : (
                  <div className="flex h-full w-full flex-col justify-between p-4 text-xs text-slate-400">
                    <span>
                      Page {activePage} layout canvas ({Math.round(pageWidth)} × {Math.round(pageHeight)})
                    </span>
                    {preview?.text ? (
                      <p className="line-clamp-6 text-[11px] leading-relaxed text-slate-500 whitespace-pre-wrap">
                        {preview.text}
                      </p>
                    ) : null}
                  </div>
                )}

                {pageBBoxes.map((box, index) => (
                  <div
                    key={`${box.page}-${box.x0}-${box.y0}-${index}`}
                    data-testid="citation-bbox-overlay"
                    aria-label={`Highlighted region ${index + 1} on page ${box.page}`}
                    className="pointer-events-none absolute rounded-sm border-2 border-amber-500 bg-amber-300/30"
                    style={{
                      left: `${(box.x0 * 100).toFixed(2)}%`,
                      top: `${(box.y0 * 100).toFixed(2)}%`,
                      width: `${((box.x1 - box.x0) * 100).toFixed(2)}%`,
                      height: `${((box.y1 - box.y0) * 100).toFixed(2)}%`,
                    }}
                  />
                ))}
              </div>
            </section>
          ) : (
            <section
              aria-label="Text citation fallback"
              className="rounded-lg border border-slate-200 bg-slate-50 p-4 space-y-2"
              data-testid="citation-non-pdf-fallback"
            >
              <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                {pdfDoc ? 'Text-only citation preview' : 'Non-PDF document preview'}
              </p>
              <p className="text-xs text-slate-600">
                {pdfDoc
                  ? 'Visual page coordinates are not available for this citation. Showing the indexed passage text.'
                  : 'Visual page bounding-box highlights are available for PDF documents. Showing the source excerpt below.'}
              </p>
              {preview?.text && (
                <pre className="max-h-64 overflow-y-auto rounded border border-slate-200 bg-white p-3 text-xs leading-relaxed text-slate-700 whitespace-pre-wrap font-sans">
                  {preview.text}
                </pre>
              )}
            </section>
          )}

          {loading && (
            <p className="text-xs text-indigo-700" role="status">
              Loading page preview…
            </p>
          )}
          {loadError && !loading && (
            <p className="text-xs text-slate-500" role="status">
              {loadError}
            </p>
          )}
        </div>
      </aside>
    </div>
  )
}

CitationPreviewDrawer.propTypes = {
  open: PropTypes.bool.isRequired,
  onClose: PropTypes.func.isRequired,
  citation: PropTypes.shape({
    source: PropTypes.string,
    page: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
    score: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
    rerank_score: PropTypes.oneOfType([PropTypes.number, PropTypes.string]),
    document: PropTypes.string,
    snippet: PropTypes.string,
    doc_type: PropTypes.string,
    project_id: PropTypes.string,
    section_heading: PropTypes.string,
    bboxes: PropTypes.arrayOf(PropTypes.object),
  }),
  projectId: PropTypes.string,
  orgId: PropTypes.string,
}
