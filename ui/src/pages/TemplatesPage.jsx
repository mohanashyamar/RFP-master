import PropTypes from 'prop-types'
import { useEffect, useRef, useState } from 'react'
import { toast } from 'sonner'
import { Button } from '../components/ui/button'
import { isEditableTarget } from '../lib/keyboard-guards'
import {
  usePromptTemplateDetail,
  usePromptTemplateMutations,
  usePromptTemplatesList,
} from '../hooks/usePromptTemplates'
import {
  slugFromLabel,
  validateTemplateId,
  validateUserTemplate,
} from '../lib/template-form'

const emptyDraft = () => ({
  id: '',
  label: '',
  domain: 'general',
  answer_system: '',
  user_template: '{{context}}\n\nQuestion: {{question}}',
  is_builtin: false,
  isNew: true,
})

function isTemplateDraftDirty(draft, detail, detailLoading) {
  if (draft.isNew) {
    const blank = emptyDraft()
    return (
      draft.label.trim() !== ''
      || draft.id.trim() !== ''
      || draft.domain.trim() !== blank.domain
      || draft.answer_system.trim() !== ''
      || draft.user_template.trim() !== blank.user_template
    )
  }
  if (detailLoading || !detail) return false
  return (
    draft.label !== detail.label
    || (draft.domain || 'general') !== (detail.domain || 'general')
    || draft.answer_system !== (detail.answer_system || '')
    || draft.user_template !== (detail.user_template || '')
  )
}

export default function TemplatesPage({ embedded = false, readOnly = false, onDirtyChange }) {
  const { data, isLoading } = usePromptTemplatesList()
  const { saveTemplate, removeTemplate } = usePromptTemplateMutations()
  const templates = data?.templates || []
  const [selectedId, setSelectedId] = useState(null)
  const [draft, setDraft] = useState(emptyDraft())
  const [idError, setIdError] = useState('')
  const [userTemplateError, setUserTemplateError] = useState('')

  const { data: detail, isLoading: detailLoading } = usePromptTemplateDetail(
    selectedId && !draft.isNew ? selectedId : null,
  )

  useEffect(() => {
    if (!selectedId || draft.isNew) return
    if (detail) {
      setDraft({
        id: detail.id,
        label: detail.label,
        domain: detail.domain || 'general',
        answer_system: detail.answer_system || '',
        user_template: detail.user_template || '',
        is_builtin: Boolean(detail.is_builtin),
        isNew: false,
      })
    }
  }, [detail, selectedId, draft.isNew])

  useEffect(() => {
    if (!onDirtyChange) return
    onDirtyChange(isTemplateDraftDirty(draft, detail, detailLoading))
  }, [draft, detail, detailLoading, onDirtyChange])

  const handleNew = () => {
    if (readOnly) return
    setSelectedId(null)
    setDraft(emptyDraft())
    setIdError('')
    setUserTemplateError('')
  }

  const handleSelect = (id) => {
    setSelectedId(id)
    setDraft((d) => ({ ...d, isNew: false }))
    setIdError('')
    setUserTemplateError('')
  }

  const handleLabelChange = (label) => {
    setDraft((d) => {
      const next = { ...d, label }
      if (d.isNew && !d.idTouched) {
        next.id = slugFromLabel(label)
      }
      return next
    })
  }

  const runValidation = () => {
    const idErr = validateTemplateId(draft.id)
    const userErr = validateUserTemplate(draft.user_template)
    setIdError(idErr)
    setUserTemplateError(userErr)
    return !idErr && !userErr
  }

  const handleSave = async () => {
    if (readOnly) return
    if (draft.is_builtin) {
      toast.message('Built-in templates cannot be overwritten. Use “Save as new”.')
      return
    }
    if (!runValidation()) return
    await saveTemplate.mutateAsync({
      id: draft.id.trim(),
      label: draft.label.trim(),
      domain: (draft.domain || 'general').trim(),
      answer_system: draft.answer_system.trim(),
      user_template: draft.user_template.trim(),
    })
    setSelectedId(draft.id.trim())
    setDraft((d) => ({ ...d, isNew: false }))
  }

  const handleSaveRef = useRef(handleSave)
  handleSaveRef.current = handleSave

  useEffect(() => {
    if (!embedded || readOnly) return
    const onKeyDown = (event) => {
      const mod = event.metaKey || event.ctrlKey
      if (!mod || event.key.toLowerCase() !== 's') return
      if (isEditableTarget(event.target)) return
      if (!isTemplateDraftDirty(draft, detail, detailLoading)) return
      event.preventDefault()
      handleSaveRef.current()
    }
    globalThis.addEventListener('keydown', onKeyDown)
    return () => globalThis.removeEventListener('keydown', onKeyDown)
  }, [embedded, readOnly, draft, detail, detailLoading])

  const handleSaveAsNew = async () => {
    if (readOnly) return
    if (!runValidation()) return
    const baseId = draft.id.trim() || slugFromLabel(draft.label)
    const newId = `${baseId}_copy`.slice(0, 64)
    await saveTemplate.mutateAsync({
      id: newId,
      label: `${draft.label.trim()} (copy)`,
      domain: (draft.domain || 'general').trim(),
      answer_system: draft.answer_system.trim(),
      user_template: draft.user_template.trim(),
    })
    setSelectedId(newId)
    setDraft((d) => ({
      ...d,
      id: newId,
      label: `${d.label.trim()} (copy)`,
      is_builtin: false,
      isNew: false,
      idTouched: true,
    }))
  }

  const handleDelete = async () => {
    if (readOnly || !selectedId || draft.is_builtin) return
    if (!globalThis.confirm(`Delete template "${draft.label}"?`)) return
    await removeTemplate.mutateAsync(selectedId)
    handleNew()
  }

  const editorBusy = saveTemplate.isPending || removeTemplate.isPending || detailLoading
  const showEditor = readOnly ? Boolean(selectedId) : (draft.isNew || selectedId)

  return (
    <div className="space-y-6">
      {!embedded && (
        <div className="flex items-center justify-between gap-4">
          <div>
            <h1 className="text-xl font-semibold text-slate-900">Prompt templates</h1>
            <p className="text-sm text-slate-600 mt-1">
              Reusable system and user prompts for library generation. Assign from the library pipeline or save here.
            </p>
          </div>
          <Button type="button" size="sm" onClick={handleNew}>
            + New template
          </Button>
        </div>
      )}
      {embedded && !readOnly && (
        <div className="flex justify-end">
          <Button type="button" size="sm" onClick={handleNew}>
            + New template
          </Button>
        </div>
      )}
      <div className="grid gap-6 lg:grid-cols-2">
        <div className="border border-slate-200 rounded-xl bg-white overflow-hidden">
          {isLoading ? (
            <p className="p-4 text-sm text-slate-500">Loading…</p>
          ) : (
            <ul className="divide-y divide-slate-100">
              {templates.map((t) => (
                <li key={t.id}>
                  <button
                    type="button"
                    onClick={() => handleSelect(t.id)}
                    className={`w-full text-left px-4 py-3 hover:bg-slate-50 ${
                      selectedId === t.id && !draft.isNew ? 'bg-indigo-50' : ''
                    }`}
                  >
                    <span className="font-medium text-slate-900">{t.label}</span>
                    {t.is_builtin && (
                      <span className="ml-2 text-xs text-slate-500 bg-slate-100 px-1.5 py-0.5 rounded">
                        built-in
                      </span>
                    )}
                    <span className="block text-xs text-slate-500 font-mono mt-0.5">{t.id}</span>
                  </button>
                </li>
              ))}
            </ul>
          )}
        </div>
        {showEditor ? (
          <div className="border border-slate-200 rounded-xl bg-white p-4 space-y-4">
            {detailLoading && !draft.isNew && (
              <p className="text-sm text-slate-500">Loading template…</p>
            )}
            {draft.is_builtin && !readOnly && (
              <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
                Built-in template — edit fields then use “Save as new” to create your own copy.
              </p>
            )}
            <label className="block text-sm">
              <span className="font-medium text-slate-700">Label</span>
              <input
                type="text"
                value={draft.label}
                disabled={readOnly}
                onChange={(e) => handleLabelChange(e.target.value)}
                className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-2 text-sm disabled:bg-slate-50"
              />
            </label>
            <label className="block text-sm">
              <span className="font-medium text-slate-700">Template id</span>
              <input
                type="text"
                value={draft.id}
                disabled={readOnly || !draft.isNew || draft.is_builtin}
                onChange={(e) => {
                  setDraft((d) => ({ ...d, id: e.target.value, idTouched: true }))
                  setIdError('')
                }}
                className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-2 text-sm font-mono disabled:bg-slate-50"
              />
              {idError && (
                <p className="text-xs text-red-600 mt-1" role="alert">
                  {idError}
                </p>
              )}
            </label>
            <label className="block text-sm">
              <span className="font-medium text-slate-700">Domain</span>
              <input
                type="text"
                value={draft.domain}
                disabled={readOnly}
                onChange={(e) => setDraft((d) => ({ ...d, domain: e.target.value }))}
                className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-2 text-sm disabled:bg-slate-50"
              />
            </label>
            <label className="block text-sm">
              <span className="font-medium text-slate-700">System prompt</span>
              <textarea
                rows={6}
                value={draft.answer_system}
                disabled={readOnly}
                onChange={(e) => setDraft((d) => ({ ...d, answer_system: e.target.value }))}
                className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-2 text-sm font-mono disabled:bg-slate-50"
              />
            </label>
            <label className="block text-sm">
              <span className="font-medium text-slate-700">User message template</span>
              <textarea
                rows={4}
                value={draft.user_template}
                disabled={readOnly}
                onChange={(e) => {
                  setDraft((d) => ({ ...d, user_template: e.target.value }))
                  setUserTemplateError('')
                }}
                className="mt-1 w-full border border-slate-300 rounded-lg px-3 py-2 text-sm font-mono disabled:bg-slate-50"
              />
              {userTemplateError && (
                <p className="text-xs text-red-600 mt-1" role="alert">
                  {userTemplateError}
                </p>
              )}
              <p className="text-xs text-slate-500 mt-1">
                Must include <code className="bg-slate-100 px-1 rounded">{'{{question}}'}</code> and typically{' '}
                <code className="bg-slate-100 px-1 rounded">{'{{context}}'}</code>
              </p>
            </label>
            {readOnly ? null : (
            <div className="flex flex-wrap gap-2">
              {!draft.is_builtin && (
                <Button type="button" disabled={editorBusy} onClick={handleSave}>
                  Save
                </Button>
              )}
              <Button
                type="button"
                variant="outline"
                disabled={editorBusy}
                onClick={handleSaveAsNew}
              >
                Save as new
              </Button>
              <Button type="button" variant="ghost" onClick={handleNew}>
                Cancel
              </Button>
              {selectedId && !draft.is_builtin && !draft.isNew && (
                <Button
                  type="button"
                  variant="outline"
                  disabled={editorBusy}
                  onClick={handleDelete}
                  className="text-red-700 border-red-200 hover:bg-red-50 ml-auto"
                >
                  Delete
                </Button>
              )}
            </div>
            )}
          </div>
        ) : (
          <p className="text-sm text-slate-500 border border-dashed border-slate-300 rounded-xl p-6">
            {readOnly ? 'Select a template to review it.' : 'Select a template to edit, or create a new one.'}
          </p>
        )}
      </div>
    </div>
  )
}

TemplatesPage.propTypes = {
  embedded: PropTypes.bool,
  readOnly: PropTypes.bool,
  onDirtyChange: PropTypes.func,
}

TemplatesPage.defaultProps = {
  embedded: false,
  readOnly: false,
  onDirtyChange: undefined,
}
