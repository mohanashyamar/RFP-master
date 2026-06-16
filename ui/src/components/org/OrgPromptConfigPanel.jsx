import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import { Button } from '../ui/button'
import {
  deleteOrgPromptConfig,
  getOrgPromptConfig,
  patchOrgPromptConfig,
} from '../../lib/org-admin-api'

const CONTEXT_PROFILES = [
  { id: 'default', label: 'Standard' },
  { id: 'proposals', label: 'Proposal Mode' },
]

export const OrgPromptConfigPanel = ({ orgId, readOnly }) => {
  const [values, setValues] = useState({
    answer_system: '',
    user_template: '',
    mcp_instructions: '',
    rerank_instruction: '',
    context_profile: 'default',
  })
  const [baseline, setBaseline] = useState(values)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [showAdvanced, setShowAdvanced] = useState(false)

  const applyPayload = useCallback((res) => {
    const next = {
      answer_system: res?.values?.answer_system || '',
      user_template: res?.values?.user_template || '',
      mcp_instructions: res?.values?.mcp_instructions || '',
      rerank_instruction: res?.values?.rerank_instruction || '',
      context_profile: res?.values?.context_profile || 'default',
    }
    setValues(next)
    setBaseline(next)
  }, [])

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await getOrgPromptConfig(orgId)
    applyPayload(res)
  }, [orgId, applyPayload])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  const handleSave = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const res = await patchOrgPromptConfig(orgId, {
        answer_system: values.answer_system,
        user_template: values.user_template,
        mcp_instructions: values.mcp_instructions,
        rerank_instruction: values.rerank_instruction,
        context_profile: values.context_profile,
      })
      applyPayload(res)
      setMessage('Default AI settings saved for this organization.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleReset = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    try {
      const res = await deleteOrgPromptConfig(orgId)
      applyPayload(res)
      setMessage('Reset to platform defaults.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const dirty = JSON.stringify(values) !== JSON.stringify(baseline)

  return (
    <div className="rounded-lg border border-slate-200 p-4 space-y-3">
      <h3 className="text-sm font-semibold text-slate-800">Default AI Settings</h3>
      <p className="text-xs text-slate-500">
        How the AI behaves across all projects in this org. Individual projects can override these.
      </p>
      <label className="block text-xs font-medium text-slate-700">
        AI Personality
        {' '}
        <textarea
          className="mt-1 w-full min-h-[96px] rounded border border-slate-300 p-2 text-sm"
          value={values.answer_system}
          onChange={(e) => setValues((v) => ({ ...v, answer_system: e.target.value }))}
          disabled={readOnly}
          maxLength={8000}
        />
      </label>
      <label className="block text-xs font-medium text-slate-700">
        AI Assistant Instructions (Cursor / Claude Desktop)
        {' '}
        <textarea
          className="mt-1 w-full min-h-[72px] rounded border border-slate-300 p-2 text-sm"
          value={values.mcp_instructions}
          onChange={(e) => setValues((v) => ({ ...v, mcp_instructions: e.target.value }))}
          disabled={readOnly}
          maxLength={8000}
        />
      </label>
      <label className="block text-xs font-medium text-slate-700">
        Answer Style
        {' '}
        <select
          className="mt-1 w-full rounded border border-slate-300 p-2 text-sm"
          value={values.context_profile}
          onChange={(e) => setValues((v) => ({ ...v, context_profile: e.target.value }))}
          disabled={readOnly}
        >
          {CONTEXT_PROFILES.map((p) => (
            <option key={p.id} value={p.id}>{p.label}</option>
          ))}
        </select>
      </label>
      <button
        type="button"
        className="text-xs text-slate-600 underline"
        onClick={() => setShowAdvanced((v) => !v)}
      >
        {showAdvanced ? 'Hide advanced settings' : 'Advanced settings'}
      </button>
      {showAdvanced && (
        <div className="space-y-3">
          <label className="block text-xs font-medium text-slate-700">
            Question Format
            {' '}
            <textarea
              className="mt-1 w-full min-h-[64px] rounded border border-slate-300 p-2 text-sm font-mono"
              value={values.user_template}
              onChange={(e) => setValues((v) => ({ ...v, user_template: e.target.value }))}
              disabled={readOnly}
            />
          </label>
          <label className="block text-xs font-medium text-slate-700">
            Search Focus
            {' '}
            <textarea
              className="mt-1 w-full min-h-[48px] rounded border border-slate-300 p-2 text-sm"
              value={values.rerank_instruction}
              onChange={(e) => setValues((v) => ({ ...v, rerank_instruction: e.target.value }))}
              disabled={readOnly}
              maxLength={500}
            />
          </label>
        </div>
      )}
      {error && <p className="text-xs text-red-600">{error}</p>}
      {message && <p className="text-xs text-green-700">{message}</p>}
      <div className="flex gap-2">
        <Button type="button" onClick={handleSave} disabled={readOnly || busy || !dirty}>
          Save AI settings
        </Button>
        <Button type="button" variant="outline" onClick={handleReset} disabled={readOnly || busy}>
          Reset to defaults
        </Button>
      </div>
    </div>
  )
}

OrgPromptConfigPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}

OrgPromptConfigPanel.defaultProps = {
  orgId: '',
  readOnly: false,
}
