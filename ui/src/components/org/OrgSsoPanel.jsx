import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import {
  deleteOrgSso,
  getOrgSso,
  putOrgSso,
  testOrgSso,
} from '../../lib/org-admin-api'

export const OrgSsoPanel = ({ orgId, readOnly }) => {
  const [config, setConfig] = useState(null)
  const [provider, setProvider] = useState('oidc')
  const [discoveryUrl, setDiscoveryUrl] = useState('')
  const [clientId, setClientId] = useState('')
  const [clientSecret, setClientSecret] = useState('')
  const [samlMetadataUrl, setSamlMetadataUrl] = useState('')
  const [samlEntityId, setSamlEntityId] = useState('')
  const [enabled, setEnabled] = useState(false)
  const [forceSso, setForceSso] = useState(false)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')

  const applyConfig = useCallback((res) => {
    setConfig(res)
    setProvider(res.provider || 'oidc')
    setDiscoveryUrl(res.discovery_url || '')
    setClientId(res.client_id || '')
    setSamlMetadataUrl(res.saml_metadata_url || '')
    setSamlEntityId(res.saml_entity_id || '')
    setEnabled(Boolean(res.enabled))
    setForceSso(Boolean(res.force_sso))
    setClientSecret('')
  }, [])

  const refresh = useCallback(async () => {
    if (!orgId) return
    const res = await getOrgSso(orgId)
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
        provider,
        enabled,
        force_sso: forceSso,
      }
      if (provider === 'oidc') {
        body.discovery_url = discoveryUrl.trim() || null
        body.client_id = clientId.trim() || null
        if (clientSecret.trim()) {
          body.client_secret = clientSecret.trim()
        }
      } else {
        body.saml_metadata_url = samlMetadataUrl.trim() || null
        body.saml_entity_id = samlEntityId.trim() || null
      }
      const res = await putOrgSso(orgId, body)
      applyConfig(res)
      setMessage('SSO settings saved.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleTest = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await testOrgSso(orgId)
      setMessage(provider === 'saml' ? 'SAML metadata test succeeded.' : 'OIDC discovery test succeeded.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDelete = async () => {
    if (!orgId || readOnly) return
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const res = await deleteOrgSso(orgId)
      applyConfig(res)
      setMessage('SSO configuration removed.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (!orgId) return null
  if (!config) {
    return <p className="text-sm text-slate-500">Loading SSO settings…</p>
  }

  const authorizeUrl =
    config.enabled && config.authorize_path
      ? `${globalThis.location.origin.replace(':3000', ':8000')}${config.authorize_path}`
      : null

  return (
    <div className="border border-slate-200 rounded-xl p-4 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">Single sign-on</h3>
      <p className="text-xs text-slate-500">
        Connect an OpenID Connect or SAML identity provider for this organization.
      </p>
      {message && (
        <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
          {message}
        </p>
      )}
      {error && (
        <p className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2" role="alert">
          {error}
        </p>
      )}
      <label className="block text-xs font-medium text-slate-700">
        <span className="block">Provider</span>
        <select
          value={provider}
          disabled={readOnly || busy}
          onChange={(e) => setProvider(e.target.value)}
          className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
        >
          <option value="oidc">OpenID Connect</option>
          <option value="saml">SAML 2.0</option>
        </select>
      </label>
      <label className="flex items-center gap-2 text-sm text-slate-700">
        <input
          type="checkbox"
          checked={enabled}
          disabled={readOnly || busy}
          onChange={(e) => setEnabled(e.target.checked)}
        />
        <span>Enable SSO</span>
      </label>
      <label className="flex items-center gap-2 text-sm text-slate-700">
        <input
          type="checkbox"
          checked={forceSso}
          disabled={readOnly || busy}
          onChange={(e) => setForceSso(e.target.checked)}
        />
        <span>Require SSO (block org password login)</span>
      </label>
      {provider === 'oidc' ? (
        <>
          <label className="block text-xs font-medium text-slate-700">
            <span className="block">Discovery URL</span>
            <input
              value={discoveryUrl}
              disabled={readOnly || busy}
              onChange={(e) => setDiscoveryUrl(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
              placeholder="https://login.microsoftonline.com/{tenant}/v2.0"
            />
          </label>
          <label className="block text-xs font-medium text-slate-700">
            <span className="block">Client ID</span>
            <input
              value={clientId}
              disabled={readOnly || busy}
              onChange={(e) => setClientId(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
            />
          </label>
          <label className="block text-xs font-medium text-slate-700">
            <span className="block">Client secret</span>
            <input
              type="password"
              value={clientSecret}
              disabled={readOnly || busy}
              onChange={(e) => setClientSecret(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
              placeholder={config.has_client_secret ? 'Leave blank to keep existing secret' : ''}
            />
          </label>
        </>
      ) : (
        <>
          <label className="block text-xs font-medium text-slate-700">
            <span className="block">IdP metadata URL</span>
            <input
              value={samlMetadataUrl}
              disabled={readOnly || busy}
              onChange={(e) => setSamlMetadataUrl(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
              placeholder="https://idp.example.com/metadata.xml"
            />
          </label>
          <label className="block text-xs font-medium text-slate-700">
            <span className="block">SP entity ID (optional)</span>
            <input
              value={samlEntityId}
              disabled={readOnly || busy}
              onChange={(e) => setSamlEntityId(e.target.value)}
              className="mt-1 w-full rounded-md border border-slate-300 px-2 py-1 text-sm"
            />
          </label>
        </>
      )}
      {config.redirect_uri && (
        <p className="text-xs text-slate-500">
          Callback URL: <span className="font-mono">{config.redirect_uri}</span>
        </p>
      )}
      {authorizeUrl && (
        <p className="text-xs text-slate-500">
          Login URL: <span className="font-mono break-all">{authorizeUrl}</span>
        </p>
      )}
      {!readOnly && (
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            className="text-sm bg-indigo-600 text-white rounded-md px-3 py-1.5 disabled:opacity-50"
            disabled={busy}
            onClick={handleSave}
          >
            Save
          </button>
          <button
            type="button"
            className="text-sm border border-slate-300 rounded-md px-3 py-1.5 disabled:opacity-50"
            disabled={busy}
            onClick={handleTest}
          >
            {provider === 'saml' ? 'Test metadata' : 'Test discovery'}
          </button>
          <button
            type="button"
            className="text-sm text-red-600 disabled:opacity-50"
            disabled={busy}
            onClick={handleDelete}
          >
            Remove
          </button>
        </div>
      )}
    </div>
  )
}

OrgSsoPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}
