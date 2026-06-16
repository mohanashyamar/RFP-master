import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import { Button } from '../ui/button'
import {
  deleteOrgCollectionPrompt,
  listOrgCollectionPrompts,
  putOrgCollectionPrompt,
} from '../../lib/org-admin-api'

const emptyForm = () => ({
  corpus_type: '',
  label: '',
  preamble: '',
  rerank_instruction: '',
})

export const OrgCollectionPromptsPanel = ({ orgId, readOnly }) => {
  const [items, setItems] = useState([])
  const [form, setForm] = useState(emptyForm())
  const [editing, setEditing] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [showAdvanced, setShowAdvanced] = useState(false)

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await listOrgCollectionPrompts(orgId)
    setItems(res?.items || [])
  }, [orgId])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  const handleEdit = (row) => {
    setEditing(row.corpus_type)
    setForm({
      corpus_type: row.corpus_type,
      label: row.label,
      preamble: row.preamble,
      rerank_instruction: row.rerank_instruction || '',
    })
  }

  const handleSave = async () => {
    if (!orgId || readOnly || !form.corpus_type.trim() || !form.label.trim()) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await putOrgCollectionPrompt(orgId, form.corpus_type, form)
      setMessage('Document type saved.')
      setEditing('')
      setForm(emptyForm())
      await refresh()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDelete = async (corpusType) => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    try {
      await deleteOrgCollectionPrompt(orgId, corpusType)
      if (editing === corpusType) {
        setEditing('')
        setForm(emptyForm())
      }
      await refresh()
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="rounded-lg border border-slate-200 p-4 space-y-3">
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm font-semibold text-slate-800">Document Type Instructions</h3>
        {!readOnly && (
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setEditing('')
              setForm(emptyForm())
            }}
          >
            + Add document type
          </Button>
        )}
      </div>
      <p className="text-xs text-slate-500">
        Tell the AI how to read each type of document differently.
      </p>
      {items.map((row) => (
        <div key={row.corpus_type} className="rounded border border-slate-100 p-2 text-sm">
          <div className="flex justify-between gap-2">
            <div>
              <div className="font-medium">{row.label}</div>
              <div className="text-xs text-slate-500">{row.corpus_type}</div>
            </div>
            {!readOnly && (
              <div className="flex gap-2">
                <button type="button" className="text-xs underline" onClick={() => handleEdit(row)}>
                  Edit
                </button>
                <button type="button" className="text-xs text-red-600 underline" onClick={() => handleDelete(row.corpus_type)}>
                  Delete
                </button>
              </div>
            )}
          </div>
          {row.preamble && <p className="mt-1 text-xs text-slate-600 line-clamp-2">{row.preamble}</p>}
        </div>
      ))}
      {(editing || form.corpus_type || form.label) && (
        <div className="space-y-2 border-t border-slate-100 pt-3">
          <label className="block text-xs font-medium text-slate-700">
            Document type name
            {' '}
            <input
              className="mt-1 w-full rounded border border-slate-300 p-2 text-sm"
              value={form.label}
              onChange={(e) => setForm((f) => ({ ...f, label: e.target.value }))}
              disabled={readOnly}
            />
          </label>
          <label className="block text-xs font-medium text-slate-700">
            Document type identifier
            {' '}
            <input
              className="mt-1 w-full rounded border border-slate-300 p-2 text-sm font-mono"
              value={form.corpus_type}
              onChange={(e) => setForm((f) => ({ ...f, corpus_type: e.target.value }))}
              disabled={readOnly || Boolean(editing)}
            />
          </label>
          <label className="block text-xs font-medium text-slate-700">
            Reading Instructions
            {' '}
            <textarea
              className="mt-1 w-full min-h-[96px] rounded border border-slate-300 p-2 text-sm"
              value={form.preamble}
              onChange={(e) => setForm((f) => ({ ...f, preamble: e.target.value }))}
              disabled={readOnly}
              maxLength={2000}
            />
          </label>
          <button
            type="button"
            className="text-xs text-slate-600 underline"
            onClick={() => setShowAdvanced((v) => !v)}
          >
            {showAdvanced ? 'Hide advanced settings' : 'Advanced settings'}
          </button>
          {showAdvanced && (
            <label className="block text-xs font-medium text-slate-700">
              Search Focus
              {' '}
              <textarea
                className="mt-1 w-full min-h-[48px] rounded border border-slate-300 p-2 text-sm"
                value={form.rerank_instruction}
                onChange={(e) => setForm((f) => ({ ...f, rerank_instruction: e.target.value }))}
                disabled={readOnly}
                maxLength={500}
              />
            </label>
          )}
          <Button type="button" onClick={handleSave} disabled={readOnly || busy}>
            Save document type
          </Button>
        </div>
      )}
      {error && <p className="text-xs text-red-600">{error}</p>}
      {message && <p className="text-xs text-green-700">{message}</p>}
    </div>
  )
}

OrgCollectionPromptsPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}

OrgCollectionPromptsPanel.defaultProps = {
  orgId: '',
  readOnly: false,
}
