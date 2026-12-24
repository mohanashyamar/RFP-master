import PropTypes from 'prop-types'
import { useEffect, useState } from 'react'
import { Button } from '../../../components/ui/button'
import {
  assignBehaviorProfile,
  clearLibraryPromptOverrides,
} from '../../../studio/builder-api'
import { listPromptTemplates } from '../../../studio/templates-api'

export const GeneratorBehaviorProfileSection = ({
  projectId,
  behaviorProfileId,
  hasPromptOverrideFiles,
  readOnly = false,
  onLinked,
  onOverridesCleared,
}) => {
  const [profiles, setProfiles] = useState([])
  const [selectedId, setSelectedId] = useState(behaviorProfileId || '')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  useEffect(() => {
    setSelectedId(behaviorProfileId || '')
  }, [behaviorProfileId])

  useEffect(() => {
    listPromptTemplates()
      .then((res) => setProfiles(res.templates || []))
      .catch(() => setProfiles([]))
  }, [])

  const handleLinkProfile = async () => {
    if (readOnly || !projectId || !selectedId) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const res = await assignBehaviorProfile(projectId, selectedId)
      onLinked(res.behavior_profile_id)
      setMessage(`Linked behavior profile: ${res.profile_label || res.behavior_profile_id}`)
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleClearOverrides = async () => {
    if (readOnly || !projectId) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await clearLibraryPromptOverrides(projectId)
      onOverridesCleared()
      setMessage('Local prompt overrides cleared. The linked behavior profile now supplies prompts.')
    } catch (err) {
      setError(err.message)
    } finally {
      setBusy(false)
    }
  }

  const activeProfile = profiles.find((row) => row.id === behaviorProfileId)

  return (
    <div className="rounded-lg border border-slate-200 bg-slate-50 p-3 space-y-2">
      <div>
        <p className="text-sm font-medium text-slate-800">Behavior profile</p>
        <p className="text-xs text-slate-600">
          Reference an org profile by id. Local system/user prompts override profile fields until cleared.
        </p>
      </div>
      {behaviorProfileId && (
        <p className="text-xs text-slate-700">
          Active: <code className="bg-white px-1 rounded">{behaviorProfileId}</code>
          {activeProfile?.label ? ` (${activeProfile.label})` : ''}
        </p>
      )}
      {hasPromptOverrideFiles && (
        <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded px-2 py-1.5">
          This library still has local prompt files. Clear overrides so the behavior profile can take effect.
        </p>
      )}
      <label className="block">
        <span className="block text-xs text-slate-700">Select profile</span>
        <select
          className="mt-1 w-full border rounded px-2 py-1 text-sm"
          value={selectedId}
          disabled={readOnly}
          onChange={(e) => setSelectedId(e.target.value)}
        >
          <option value="">None</option>
          {profiles.map((row) => (
            <option key={row.id} value={row.id}>
              {row.label}
              {row.is_builtin ? ' (built-in)' : ''}
            </option>
          ))}
        </select>
      </label>
      <div className="flex flex-wrap gap-2">
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={readOnly || busy || !selectedId}
          onClick={handleLinkProfile}
        >
          Link profile
        </Button>
        <Button
          type="button"
          size="sm"
          variant="outline"
          disabled={readOnly || busy || !behaviorProfileId}
          onClick={handleClearOverrides}
        >
          Clear local overrides
        </Button>
      </div>
      {error && <p className="text-xs text-red-700">{error}</p>}
      {message && <p className="text-xs text-emerald-700">{message}</p>}
    </div>
  )
}

GeneratorBehaviorProfileSection.propTypes = {
  projectId: PropTypes.string,
  behaviorProfileId: PropTypes.string,
  hasPromptOverrideFiles: PropTypes.bool,
  readOnly: PropTypes.bool,
  onLinked: PropTypes.func.isRequired,
  onOverridesCleared: PropTypes.func.isRequired,
}

GeneratorBehaviorProfileSection.defaultProps = {
  projectId: '',
  behaviorProfileId: '',
  hasPromptOverrideFiles: false,
  readOnly: false,
}
