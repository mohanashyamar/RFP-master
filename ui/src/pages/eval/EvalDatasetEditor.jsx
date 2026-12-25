import { useState } from 'react'
import PropTypes from 'prop-types'

/**
 * Parse bulk JSON array or CSV lines (question,expected_answer,expected_sources) into golden items.
 */
export function parseBulkGoldenItems(rawText) {
  const trimmed = String(rawText || '').trim()
  if (!trimmed) return []

  if (trimmed.startsWith('[')) {
    const parsed = JSON.parse(trimmed)
    if (!Array.isArray(parsed)) {
      throw new Error('JSON import must be an array of Q&A objects.')
    }
    return parsed
      .map((row) => ({
        question: String(row.question || '').trim(),
        expected_answer: String(row.expected_answer || '').trim(),
        expected_sources: Array.isArray(row.expected_sources)
          ? row.expected_sources.map((s) => String(s).trim()).filter(Boolean)
          : String(row.expected_sources || row.expected_doc_names || '')
              .split(/[;|,]/)
              .map((s) => s.trim())
              .filter(Boolean),
        tags: Array.isArray(row.tags) ? row.tags.map(String) : [],
      }))
      .filter((row) => row.question)
  }

  // CSV format: question,expected_answer,expected_sources (semicolon-separated sources)
  const lines = trimmed.split(/\r?\n/).map((l) => l.trim()).filter(Boolean)
  const startIdx = lines[0]?.toLowerCase().startsWith('question,') ? 1 : 0
  const items = []
  for (let i = startIdx; i < lines.length; i += 1) {
    const cols = lines[i].split(',').map((c) => c.trim().replace(/^"|"$/g, ''))
    const question = cols[0] || ''
    if (!question) continue
    const expected_answer = cols[1] || ''
    const expected_sources = (cols[2] || '')
      .split(';')
      .map((s) => s.trim())
      .filter(Boolean)
    items.push({ question, expected_answer, expected_sources, tags: [] })
  }
  return items
}

export function EvalDatasetEditor({ dataset, busy, onAddItems, onDeleteItem }) {
  const [question, setQuestion] = useState('')
  const [expectedAnswer, setExpectedAnswer] = useState('')
  const [expectedSources, setExpectedSources] = useState('')
  const [bulkOpen, setBulkOpen] = useState(false)
  const [bulkText, setBulkText] = useState('')
  const [parseError, setParseError] = useState('')

  if (!dataset) return null
  const items = Array.isArray(dataset.items) ? dataset.items : []

  const handleSingleSubmit = async (e) => {
    e.preventDefault()
    if (!question.trim()) return
    setParseError('')
    const sources = expectedSources
      .split(',')
      .map((s) => s.trim())
      .filter(Boolean)
    await onAddItems([
      {
        question: question.trim(),
        expected_answer: expectedAnswer.trim(),
        expected_sources: sources,
        tags: [],
      },
    ])
    setQuestion('')
    setExpectedAnswer('')
    setExpectedSources('')
  }

  const handleBulkSubmit = async () => {
    setParseError('')
    try {
      const parsed = parseBulkGoldenItems(bulkText)
      if (!parsed.length) {
        setParseError('No valid Q&A rows found. Provide a JSON array or CSV lines.')
        return
      }
      await onAddItems(parsed)
      setBulkText('')
      setBulkOpen(false)
    } catch (err) {
      setParseError(err.message || 'Could not parse bulk input.')
    }
  }

  return (
    <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">{dataset.name}</h3>
          {dataset.description ? (
            <p className="text-xs text-slate-500">{dataset.description}</p>
          ) : null}
        </div>
        <button
          type="button"
          onClick={() => setBulkOpen((v) => !v)}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs font-medium text-slate-700 hover:bg-slate-50"
        >
          {bulkOpen ? 'Close bulk import' : 'Bulk import JSON / CSV'}
        </button>
      </div>

      {bulkOpen ? (
        <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2">
          <label className="block text-xs font-medium text-slate-700">
            Paste JSON array or CSV (<code>question,expected_answer,source1;source2</code>)
            <textarea
              value={bulkText}
              onChange={(e) => setBulkText(e.target.value)}
              rows={5}
              placeholder='[{"question":"What is our uptime SLA?","expected_answer":"99.5%","expected_sources":["sla.pdf"]}]'
              className="mt-1 w-full rounded-lg border border-slate-300 bg-white p-2 font-mono text-xs"
            />
          </label>
          {parseError ? (
            <p className="text-xs text-rose-700" role="alert">{parseError}</p>
          ) : null}
          <button
            type="button"
            disabled={busy || !bulkText.trim()}
            onClick={handleBulkSubmit}
            className="rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            Import test cases
          </button>
        </div>
      ) : (
        <form onSubmit={handleSingleSubmit} className="grid gap-2 sm:grid-cols-3">
          <input
            type="text"
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            placeholder="Question…"
            aria-label="Golden question"
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
          />
          <input
            type="text"
            value={expectedAnswer}
            onChange={(e) => setExpectedAnswer(e.target.value)}
            placeholder="Expected answer (optional)"
            aria-label="Expected answer"
            className="rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
          />
          <div className="flex gap-2">
            <input
              type="text"
              value={expectedSources}
              onChange={(e) => setExpectedSources(e.target.value)}
              placeholder="Expected sources (comma-sep)"
              aria-label="Expected sources"
              className="min-w-0 flex-1 rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            />
            <button
              type="submit"
              disabled={busy || !question.trim()}
              className="shrink-0 rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              Add
            </button>
          </div>
        </form>
      )}

      {items.length === 0 ? (
        <p className="text-xs text-slate-500">No Q&amp;A test cases yet. Add one above or bulk-import JSON/CSV.</p>
      ) : (
        <ul className="divide-y divide-slate-100 text-xs">
          {items.map((item) => (
            <li key={item.item_id} className="flex items-start justify-between gap-3 py-2">
              <div className="min-w-0 space-y-0.5">
                <p className="font-medium text-slate-800">{item.question}</p>
                {item.expected_answer ? (
                  <p className="text-slate-600">Expected: {item.expected_answer}</p>
                ) : null}
                {(item.expected_sources || []).length > 0 ? (
                  <p className="text-slate-500">Sources: {item.expected_sources.join(', ')}</p>
                ) : null}
              </div>
              <button
                type="button"
                disabled={busy}
                onClick={() => onDeleteItem(item.item_id)}
                className="shrink-0 text-xs text-rose-600 hover:underline disabled:opacity-50"
              >
                Remove
              </button>
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

EvalDatasetEditor.propTypes = {
  dataset: PropTypes.object,
  busy: PropTypes.bool,
  onAddItems: PropTypes.func.isRequired,
  onDeleteItem: PropTypes.func.isRequired,
}
