import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import {
  deleteOrgWebhook,
  getOrgWebhook,
  putOrgWebhook,
  testOrgWebhook,
} from '../../lib/org-admin-api'

export const OrgWebhookPanel = ({ orgId, readOnly }) => {
  const [config, setConfig] = useState(null)
  const [webhookUrl, setWebhookUrl] = useState('')
  const [webhookSecret, setWebhookSecret] = useState('')
  const [enabled, setEnabled] = useState(false)
  const [timeoutSeconds, setTimeoutSeconds] = useState(10)
  const [maxAttempts, setMaxAttempts] = useState(3)
  const [backoffText, setBackoffText] = useState('5, 30, 120')
  const [panelBusy, setPanelBusy] = useState(false)
  const [panelError, setPanelError] = useState('')
  const [panelMessage, setPanelMessage] = useState('')

  const applyConfig = useCallback((res) => {
    setConfig(res)
    setWebhookUrl(res.webhook_url || '')
    setEnabled(Boolean(res.enabled))
    setTimeoutSeconds(Number(res.timeout_seconds) || 10)
    setMaxAttempts(Number(res.max_attempts) || 3)
    setBackoffText((res.backoff_seconds || []).join(', '))
    setWebhookSecret('')
  }, [])

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await getOrgWebhook(orgId)
    applyConfig(res)
  }, [orgId, applyConfig])

  useEffect(() => {
    refresh().catch((e) => setPanelError(e.message))
  }, [refresh])

  const handleSave = async () => {
    if (!orgId || readOnly) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      const backoff = backoffText
        .split(/[,\s]+/)
        .map((item) => Number(item.trim()))
        .filter((n) => Number.isFinite(n) && n > 0)
      const body = {
        webhook_url: webhookUrl.trim() || null,
        enabled,
        timeout_seconds: Number(timeoutSeconds),
        max_attempts: Number(maxAttempts),
        backoff_seconds: backoff,
      }
      if (webhookSecret.trim()) {
        body.webhook_secret = webhookSecret.trim()
      }
      const res = await putOrgWebhook(orgId, body)
      applyConfig(res)
      setPanelMessage('Webhook settings saved.')
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleTest = async () => {
    if (!orgId || readOnly) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      await testOrgWebhook(orgId)
      setPanelMessage('Test webhook sent.')
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleDelete = async () => {
    if (!orgId || readOnly) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      const res = await deleteOrgWebhook(orgId)
      applyConfig(res)
      setPanelMessage('Webhook configuration removed.')
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  if (!orgId) return null
  if (!config) {
    return <p className="text-sm text-slate-500">Loading webhook settings…</p>
  }

  return (
    <div className="border border-slate-200 rounded-xl p-4 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">Ingest webhooks</h3>
      <p className="text-xs text-slate-500">
        HMAC-signed completion callbacks for ingest jobs. Per-job URLs still override at start time;
        secret and retry policy apply per organization.
        {config.uses_global_secret_fallback ? ' Using platform INGEST_WEBHOOK_SECRET fallback.' : ''}
      </p>
      {panelMessage && (
        <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
          {panelMessage}
        </p>
      )}
      {panelError && (
        <p className="text-xs text-red-800 bg-red-50 border border-red-200 rounded-lg px-3 py-2">
          {panelError}
        </p>
      )}
      <label className="flex items-center gap-2 text-xs text-slate-700">
        <input
          type="checkbox"
          checked={enabled}
          disabled={readOnly || panelBusy}
          onChange={(e) => setEnabled(e.target.checked)}
        />
        {' '}
        Enable webhooks for this organization
      </label>
      <label className="block text-xs text-slate-600 space-y-1">
        <span className="block">Default webhook URL (https)</span>
        <input
          type="url"
          disabled={readOnly || panelBusy}
          value={webhookUrl}
          onChange={(e) => setWebhookUrl(e.target.value)}
          placeholder="https://example.com/hooks/ingest"
          className="w-full border border-slate-300 rounded-md px-2 py-1.5 text-sm disabled:bg-slate-50"
        />
      </label>
      <label className="block text-xs text-slate-600 space-y-1">
        <span>
          HMAC secret {config.has_secret ? '(configured — leave blank to keep)' : '(optional)'}
        </span>
        <input
          type="password"
          disabled={readOnly || panelBusy}
          value={webhookSecret}
          onChange={(e) => setWebhookSecret(e.target.value)}
          autoComplete="new-password"
          className="w-full border border-slate-300 rounded-md px-2 py-1.5 text-sm disabled:bg-slate-50"
        />
      </label>
      <details className="text-xs text-slate-600">
        <summary className="cursor-pointer font-medium text-slate-700">Advanced retry settings</summary>
        <div className="grid gap-3 sm:grid-cols-3 mt-3">
          <label className="block space-y-1">
            <span>Timeout (seconds)</span>
            <input
              type="number"
              min={1}
              max={300}
              disabled={readOnly || panelBusy}
              value={timeoutSeconds}
              onChange={(e) => setTimeoutSeconds(e.target.value)}
              className="w-full border border-slate-300 rounded-md px-2 py-1.5 text-sm disabled:bg-slate-50"
            />
          </label>
          <label className="block space-y-1">
            <span>Max attempts</span>
            <input
              type="number"
              min={1}
              max={20}
              disabled={readOnly || panelBusy}
              value={maxAttempts}
              onChange={(e) => setMaxAttempts(e.target.value)}
              className="w-full border border-slate-300 rounded-md px-2 py-1.5 text-sm disabled:bg-slate-50"
            />
          </label>
          <label className="block space-y-1 sm:col-span-1">
            <span>Backoff seconds</span>
            <input
              type="text"
              disabled={readOnly || panelBusy}
              value={backoffText}
              onChange={(e) => setBackoffText(e.target.value)}
              className="w-full border border-slate-300 rounded-md px-2 py-1.5 text-sm disabled:bg-slate-50"
            />
          </label>
        </div>
      </details>
      {!readOnly && (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            disabled={panelBusy}
            onClick={handleSave}
            className="text-xs px-3 py-1.5 bg-indigo-600 text-white rounded-md hover:bg-indigo-700 disabled:opacity-50"
          >
            Save webhook
          </button>
          <button
            type="button"
            disabled={panelBusy}
            onClick={handleTest}
            className="text-xs px-3 py-1.5 border border-slate-300 rounded-md hover:bg-slate-50 disabled:opacity-50"
          >
            Send test
          </button>
          {config.configured && (
            <button
              type="button"
              disabled={panelBusy}
              onClick={handleDelete}
              className="text-xs px-3 py-1.5 border border-red-300 text-red-700 rounded-md hover:bg-red-50 disabled:opacity-50"
            >
              Remove config
            </button>
          )}
        </div>
      )}
    </div>
  )
}

OrgWebhookPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}

OrgWebhookPanel.defaultProps = {
  orgId: '',
  readOnly: false,
}
