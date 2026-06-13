import PropTypes from 'prop-types'
import { useCallback, useEffect, useState } from 'react'
import {
  connectOrgCloudModel,
  disconnectOrgCloudModel,
  listOrgCloudModels,
} from '../../studio/model-catalog-api'

const MODEL_CLASS_LABELS = {
  offline_embedding: 'Embedding',
  offline_reranking: 'Reranker',
  online_llm: 'Online LLM',
}

const connectableSubtitle = (item) => {
  const role = MODEL_CLASS_LABELS[item.model_class] || item.model_class || 'Model'
  const provider = item.cloud_inference_provider || item.role || ''
  return provider ? `${role} · ${provider}` : role
}

export const OrgCloudInferencePanel = ({ orgId, readOnly, busy, onChanged }) => {
  const [connectable, setConnectable] = useState([])
  const [connected, setConnected] = useState([])
  const [apiKeys, setApiKeys] = useState({})
  const [panelBusy, setPanelBusy] = useState(false)
  const [panelError, setPanelError] = useState('')
  const [panelMessage, setPanelMessage] = useState('')

  const refreshModels = useCallback(async () => {
    if (!orgId) return
    const res = await listOrgCloudModels(orgId)
    setConnectable(res.connectable || [])
    setConnected(res.connected || [])
  }, [orgId])

  useEffect(() => {
    refreshModels().catch((e) => setPanelError(e.message))
  }, [refreshModels])

  const notifyChanged = async () => {
    await refreshModels()
    onChanged?.()
  }

  const handleConnect = async (platformModelId) => {
    const apiKey = (apiKeys[platformModelId] || '').trim()
    if (!orgId || !apiKey) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      await connectOrgCloudModel(orgId, { platform_model_id: platformModelId, api_key: apiKey })
      setApiKeys((prev) => ({ ...prev, [platformModelId]: '' }))
      setPanelMessage('Model connected.')
      await notifyChanged()
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  const handleDisconnect = async (orgModelId) => {
    if (!orgId) return
    setPanelBusy(true)
    setPanelError('')
    setPanelMessage('')
    try {
      await disconnectOrgCloudModel(orgId, orgModelId)
      setPanelMessage('Model disconnected.')
      await notifyChanged()
    } catch (e) {
      setPanelError(e.message)
    } finally {
      setPanelBusy(false)
    }
  }

  if (!orgId) return null

  const disconnected = connectable.filter((item) => !item.connected)

  return (
    <div className="border border-slate-200 rounded-xl p-4 space-y-3">
      <h3 className="text-sm font-semibold text-slate-900">Cloud inference models</h3>
      <p className="text-xs text-slate-500">
        Connect vendor-provisioned cloud embedding, rerank, and online LLM models with your organization API key.
      </p>
      {panelMessage && (
        <p className="text-xs text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg px-3 py-2">
          {panelMessage}
        </p>
      )}
      {panelError && (
        <p className="text-xs text-red-700 bg-red-50 border border-red-200 rounded-lg px-3 py-2" role="alert">
          {panelError}
        </p>
      )}
      {connected.length > 0 && (
        <div className="space-y-2">
          <p className="text-xs font-medium text-slate-600">Connected</p>
          <ul className="text-sm text-slate-700 space-y-2">
            {connected.map((item) => (
              <li
                key={item.id}
                className="flex flex-wrap items-center justify-between gap-2 border border-slate-100 rounded-lg px-3 py-2"
              >
                <span>
                  {item.display_name}{' '}
                  <span className="text-xs text-slate-500">
                    ({connectableSubtitle(item)})
                  </span>
                </span>
                <button
                  type="button"
                  disabled={readOnly || busy || panelBusy}
                  className="text-red-600 text-xs hover:underline disabled:opacity-50"
                  onClick={() => handleDisconnect(item.id)}
                >
                  Disconnect
                </button>
              </li>
            ))}
          </ul>
        </div>
      )}
      {disconnected.length > 0 && (
        <div className="space-y-3">
          <p className="text-xs font-medium text-slate-600">Available to connect</p>
          {disconnected.map((item) => (
            <div key={item.platform_model_id} className="border border-slate-100 rounded-lg p-3 space-y-2">
              <p className="text-sm font-medium text-slate-800">
                {item.display_name}{' '}
                <span className="text-xs text-slate-500 font-normal">({connectableSubtitle(item)})</span>
              </p>
              <input
                type="password"
                autoComplete="off"
                className="w-full border border-slate-300 rounded-lg px-2 py-1.5 text-sm"
                placeholder="API key"
                value={apiKeys[item.platform_model_id] || ''}
                disabled={readOnly || busy || panelBusy}
                onChange={(e) =>
                  setApiKeys((prev) => ({ ...prev, [item.platform_model_id]: e.target.value }))
                }
              />
              <button
                type="button"
                disabled={readOnly || busy || panelBusy || !(apiKeys[item.platform_model_id] || '').trim()}
                className="px-3 py-1.5 text-xs bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
                onClick={() => handleConnect(item.platform_model_id)}
              >
                Connect
              </button>
            </div>
          ))}
        </div>
      )}
      {!connectable.length && (
        <p className="text-xs text-slate-500">No connectable models are active on this platform yet.</p>
      )}
    </div>
  )
}

OrgCloudInferencePanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
  busy: PropTypes.bool,
  onChanged: PropTypes.func,
}
