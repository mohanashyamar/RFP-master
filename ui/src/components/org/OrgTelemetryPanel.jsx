import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import {
  deleteOrgTelemetry,
  getOrgTelemetry,
  patchOrgTelemetry,
} from '../../lib/org-admin-api'

export const OrgTelemetryPanel = ({ orgId, readOnly }) => {
  const [config, setConfig] = useState(null)
  const [enabled, setEnabled] = useState(false)
  const [otlpEndpoint, setOtlpEndpoint] = useState('')
  const [serviceName, setServiceName] = useState('')
  const [headerKey, setHeaderKey] = useState('')
  const [headerValue, setHeaderValue] = useState('')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const applyConfig = useCallback((res) => {
    setConfig(res)
    setEnabled(Boolean(res.enabled))
    setOtlpEndpoint(res.otlp_endpoint || '')
    setServiceName(res.service_name || '')
    setHeaderKey('')
    setHeaderValue('')
  }, [])

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await getOrgTelemetry(orgId)
    applyConfig(res)
  }, [orgId, applyConfig])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  const handleSave = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const body = {
        enabled,
        otlp_endpoint: otlpEndpoint.trim() || null,
        service_name: serviceName.trim() || null,
      }
      if (headerKey.trim() && headerValue.trim()) {
        body.headers = { [headerKey.trim()]: headerValue.trim() }
      }
      const res = await patchOrgTelemetry(orgId, body)
      applyConfig(res)
      setMessage('Telemetry settings saved.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleReset = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const res = await deleteOrgTelemetry(orgId)
      applyConfig(res)
      setMessage('Telemetry reset to platform defaults.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (!orgId) return null

  return (
    <div className="border border-slate-200 rounded-lg p-3 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">OpenTelemetry export</h3>
      <p className="text-xs text-slate-500">
        Export retrieval trace spans to a per-org OTLP endpoint.
        {config?.configured ? ' Custom config active.' : ' Using platform defaults.'}
      </p>
      {error && <p className="text-xs text-red-700">{error}</p>}
      {message && <p className="text-xs text-emerald-700">{message}</p>}
      <label className="flex items-center gap-2 text-xs text-slate-700">
        <input
          type="checkbox"
          checked={enabled}
          disabled={readOnly || busy}
          onChange={(e) => setEnabled(e.target.checked)}
        />
        <span>Enable OTLP export for this organization</span>
      </label>
      <label className="block text-xs text-slate-600">
        <span className="block">OTLP endpoint</span>
        <input
          type="text"
          value={otlpEndpoint}
          disabled={readOnly}
          onChange={(e) => setOtlpEndpoint(e.target.value)}
          placeholder="grpc://otel-collector:4317"
          className="mt-1 block w-full text-sm border border-slate-300 rounded-md px-2 py-1 disabled:opacity-50"
        />
      </label>
      <label className="block text-xs text-slate-600">
        <span className="block">Service name</span>
        <input
          type="text"
          value={serviceName}
          disabled={readOnly}
          onChange={(e) => setServiceName(e.target.value)}
          className="mt-1 block w-full text-sm border border-slate-300 rounded-md px-2 py-1 disabled:opacity-50"
        />
      </label>
      <div className="grid gap-2 sm:grid-cols-2">
        <label className="block text-xs text-slate-600">
          <span className="block">Header key (optional)</span>
          <input
            type="text"
            value={headerKey}
            disabled={readOnly}
            onChange={(e) => setHeaderKey(e.target.value)}
            className="mt-1 block w-full text-sm border border-slate-300 rounded-md px-2 py-1 disabled:opacity-50"
          />
        </label>
        <label className="block text-xs text-slate-600">
          <span className="block">Header value</span>
          <input
            type="password"
            value={headerValue}
            disabled={readOnly}
            onChange={(e) => setHeaderValue(e.target.value)}
            placeholder={config?.has_headers ? 'Leave blank to keep existing' : ''}
            className="mt-1 block w-full text-sm border border-slate-300 rounded-md px-2 py-1 disabled:opacity-50"
          />
        </label>
      </div>
      {!readOnly && (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={handleSave}
            className="text-xs px-3 py-1.5 bg-indigo-600 text-white rounded-md disabled:opacity-50"
          >
            Save
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={handleReset}
            className="text-xs px-3 py-1.5 border border-slate-300 rounded-md disabled:opacity-50"
          >
            Reset to defaults
          </button>
        </div>
      )}
    </div>
  )
}

OrgTelemetryPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}

OrgTelemetryPanel.defaultProps = {
  orgId: null,
  readOnly: false,
}
