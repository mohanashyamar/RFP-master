import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import { Button } from '../ui/button'
import {
  deleteOrgBehaviorProfile,
  getOrgBehaviorProfile,
  listOrgBehaviorProfiles,
  saveOrgBehaviorProfile,
} from '../../lib/org-admin-api'

const emptyForm = () => ({
  id: '',
  label: '',
  domain: 'general',
  answer_system: '',
  user_template: '{{context}}\n\nQuestion: {{question}}',
  mcp_instructions: '',
})

export const OrgBehaviorProfilesPanel = ({ orgId, readOnly }) => {
  const [items, setItems] = useState([])
  const [form, setForm] = useState(emptyForm())
  const [editing, setEditing] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await listOrgBehaviorProfiles()
    setItems(res?.templates || [])
  }, [orgId])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  const handleSelect = async (row) => {
    setError('')
    setMessage('')
    if (row.is_builtin) {
      const detail = await getOrgBehaviorProfile(row.id)
      setEditing(row.id)
      setForm({
        id: detail.id,
        label: detail.label,
        domain: detail.domain,
        answer_system: detail.answer_system,
        user_template: detail.user_template,
        mcp_instructions: detail.mcp_instructions || '',
      })
      return
    }
    setEditing(row.id)
    const detail = await getOrgBehaviorProfile(row.id)
    setForm({
      id: detail.id,
      label: detail.label,
      domain: detail.domain,
      answer_system: detail.answer_system,
      user_template: detail.user_template,
      mcp_instructions: detail.mcp_instructions || '',
    })
  }

  const handleCreate = () => {
    setEditing('')
    setForm(emptyForm())
    setMessage('')
    setError('')
  }

  const handleSave = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await saveOrgBehaviorProfile(form)
      await refresh()
      setEditing(form.id)
      setMessage('Behavior profile saved. Link it from a library Generator step.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDelete = async (profileId) => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    try {
      await deleteOrgBehaviorProfile(profileId)
      if (editing === profileId) {
        setEditing('')
        setForm(emptyForm())
      }
      await refresh()
      setMessage('Behavior profile deleted.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="rounded-lg border border-slate-200 bg-white p-4 shadow-sm">
      <div className="mb-3 flex items-center justify-between gap-2">
        <div>
          <h3 className="text-sm font-semibold text-slate-900">Behavior Profiles</h3>
          <p className="text-xs text-slate-600">
            Reusable prompt bundles. Link one from the library Generator panel; local prompt overrides take precedence until cleared.
          </p>
        </div>
        {!readOnly && (
          <Button type="button" variant="outline" size="sm" onClick={handleCreate}>
            New profile
          </Button>
        )}
      </div>
      {error && <p className="mb-2 text-sm text-red-600">{error}</p>}
      {message && <p className="mb-2 text-sm text-emerald-700">{message}</p>}
      <div className="grid gap-4 md:grid-cols-2">
        <ul className="space-y-2 text-sm">
          {items.map((row) => (
            <li key={row.id} className="flex items-center justify-between rounded border border-slate-100 px-2 py-1">
              <button
                type="button"
                className="text-left text-slate-800 hover:underline"
                onClick={() => handleSelect(row).catch((e) => setError(e.message))}
              >
                {row.label}
                {row.is_builtin ? ' (built-in)' : ''}
              </button>
              {!readOnly && !row.is_builtin && (
                <Button
                  type="button"
                  variant="ghost"
                  size="sm"
                  onClick={() => handleDelete(row.id)}
                  disabled={busy}
                >
                  Delete
                </Button>
              )}
            </li>
          ))}
        </ul>
        <div className="space-y-2">
          <label className="block text-xs font-medium text-slate-700" htmlFor="profile-id">
            Profile ID
          </label>
          <input
            id="profile-id"
            className="w-full rounded border border-slate-200 px-2 py-1 text-sm"
            value={form.id}
            disabled={readOnly || Boolean(editing)}
            onChange={(e) => setForm((v) => ({ ...v, id: e.target.value }))}
          />
          <label className="block text-xs font-medium text-slate-700" htmlFor="profile-label">
            Label
          </label>
          <input
            id="profile-label"
            className="w-full rounded border border-slate-200 px-2 py-1 text-sm"
            value={form.label}
            disabled={readOnly || (editing && items.find((i) => i.id === editing)?.is_builtin)}
            onChange={(e) => setForm((v) => ({ ...v, label: e.target.value }))}
          />
          <label className="block text-xs font-medium text-slate-700" htmlFor="profile-answer">
            Answer system prompt
          </label>
          <textarea
            id="profile-answer"
            className="min-h-[120px] w-full rounded border border-slate-200 px-2 py-1 text-sm"
            value={form.answer_system}
            disabled={readOnly || (editing && items.find((i) => i.id === editing)?.is_builtin)}
            onChange={(e) => setForm((v) => ({ ...v, answer_system: e.target.value }))}
          />
          {!readOnly && !(editing && items.find((i) => i.id === editing)?.is_builtin) && (
            <Button type="button" size="sm" onClick={handleSave} disabled={busy}>
              Save profile
            </Button>
          )}
        </div>
      </div>
    </div>
  )
}

OrgBehaviorProfilesPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}

OrgBehaviorProfilesPanel.defaultProps = {
  orgId: '',
  readOnly: false,
}
