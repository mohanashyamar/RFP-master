import PropTypes from 'prop-types'
import { useState } from 'react'
import { usePromptTemplatesList } from '../hooks/usePromptTemplates'
import { getPromptTemplate } from '../studio/templates-api'

export const TemplatePickerList = ({ onSelect, busy: externalBusy }) => {
  const { data, isLoading, error } = usePromptTemplatesList()
  const [loadingId, setLoadingId] = useState(null)
  const templates = data?.templates || []
  const busy = externalBusy || isLoading || Boolean(loadingId)

  const handleSelect = async (item) => {
    setLoadingId(item.id)
    try {
      const full = await getPromptTemplate(item.id)
      onSelect(full)
    } catch {
      /* caller may surface errors */
    } finally {
      setLoadingId(null)
    }
  }

  const handleDragStart = (event, templateId) => {
    event.dataTransfer.setData('application/x-rfp-template-id', templateId)
    event.dataTransfer.setData('text/plain', templateId)
    event.dataTransfer.effectAllowed = 'copy'
  }

  if (isLoading) {
    return <p className="text-sm text-slate-500">Loading templates…</p>
  }
  if (error) {
    return <p className="text-sm text-red-700" role="alert">{error.message}</p>
  }
  if (templates.length === 0) {
    return <p className="text-sm text-slate-500">No templates found.</p>
  }

  return (
    <ul className="space-y-2" aria-label="Prompt templates">
      {templates.map((t) => (
        <li key={t.id}>
          <button
            type="button"
            disabled={busy}
            draggable={!busy}
            onDragStart={(event) => handleDragStart(event, t.id)}
            onClick={() => handleSelect(t)}
            className="w-full text-left px-3 py-2.5 rounded-lg border border-slate-200 hover:bg-slate-50 disabled:opacity-50"
          >
            <span className="font-medium text-slate-900">{t.label}</span>
            <span className="block text-xs text-slate-500 mt-0.5">
              {t.domain}
              {t.is_builtin ? ' · built-in' : ''}
              {loadingId === t.id ? ' · loading…' : ''}
            </span>
          </button>
        </li>
      ))}
    </ul>
  )
}

TemplatePickerList.propTypes = {
  onSelect: PropTypes.func.isRequired,
  busy: PropTypes.bool,
}
