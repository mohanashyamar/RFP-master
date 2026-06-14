import PropTypes from 'prop-types'
import { useCallback, useState } from 'react'
import { exportProject, getMcpSnippet } from '../../../studio/api'
import { useOrg } from '../../../context/OrgContext'
import { ApiCodeExportPanel } from './ApiCodeExportPanel'

export function ConnectPanel({ projectId, connectBlock, onChange, disabled, hideMcpToggle = false }) {
  const { activeOrgId } = useOrg()
  const [mcpText, setMcpText] = useState('')
  const [exportPath, setExportPath] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const mcpEnabled = connectBlock?.mcp !== false

  const handleMcp = async () => {
    if (!projectId) return
    setBusy(true)
    setError('')
    try {
      const res = await getMcpSnippet(projectId)
      setMcpText(res.text || res.snippet || '')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleExport = async () => {
    if (!projectId) return
    setBusy(true)
    setError('')
    try {
      const res = await exportProject(projectId)
      setExportPath(res.path || '')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleCopyMcp = useCallback(() => {
    if (mcpText) navigator.clipboard.writeText(mcpText)
  }, [mcpText])

  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-600">
        Export this library for MCP assistants or IT deployment scaffolds.
      </p>
      {!hideMcpToggle && (
        <label className="flex items-center gap-2 text-sm">
          <input
            type="checkbox"
            checked={mcpEnabled}
            disabled={disabled}
            onChange={(e) => onChange({ ...connectBlock, mcp: e.target.checked })}
          />
          <span>Enable MCP connection for this library</span>
        </label>
      )}
      {error && <p className="text-xs text-red-700 bg-red-50 p-2 rounded">{error}</p>}
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={disabled || busy || !projectId || !mcpEnabled}
          onClick={handleMcp}
          className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg disabled:opacity-50"
        >
          Show MCP snippet
        </button>
        <button
          type="button"
          disabled={disabled || busy || !projectId}
          onClick={handleExport}
          className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg hover:bg-slate-50 disabled:opacity-50"
        >
          Export IT scaffold
        </button>
      </div>
      {mcpText && (
        <div className="space-y-2">
          <pre className="text-xs bg-slate-900 text-slate-100 p-3 rounded-lg overflow-x-auto max-h-48">{mcpText}</pre>
          <button type="button" onClick={handleCopyMcp} className="text-sm text-indigo-600 hover:underline">
            Copy to clipboard
          </button>
        </div>
      )}
      {exportPath && (
        <p className="text-xs text-slate-500">Exported to: {exportPath}</p>
      )}
      <ApiCodeExportPanel projectId={projectId} orgId={activeOrgId} />
    </div>
  )
}

const connectBlockPropType = PropTypes.shape({
  mcp: PropTypes.bool,
})

ConnectPanel.propTypes = {
  projectId: PropTypes.string,
  connectBlock: connectBlockPropType,
  onChange: PropTypes.func,
  disabled: PropTypes.bool,
  hideMcpToggle: PropTypes.bool,
}
