import PropTypes from 'prop-types'
import { useState } from 'react'
import { useMutation } from '@tanstack/react-query'
import { Button } from '../ui/button'
import { PROVIDER_PRESETS } from '../CredentialForm'
import { fetchProviderModels, listAdminModels, provisionModel } from '../../studio/model-catalog-api'

const EMPTY_CONNECTION = {
  provider: 'openai',
  base_url: PROVIDER_PRESETS.openai.base_url,
  api_key: '',
}

export const VendorOnlineLlmDiscover = ({ onProvisioned }) => {
  const [connection, setConnection] = useState(EMPTY_CONNECTION)
  const [results, setResults] = useState([])
  const [registeredIds, setRegisteredIds] = useState(new Set())
  const [searchError, setSearchError] = useState('')
  const [searching, setSearching] = useState(false)
  const [registeringId, setRegisteringId] = useState('')

  const registerMutation = useMutation({
    mutationFn: (modelId) =>
      provisionModel({
        repo_id: modelId,
        display_name: modelId,
        model_class: 'online_llm',
        provider_tag: connection.provider.trim() || 'openai',
        base_url: connection.base_url.trim() || null,
        api_key: connection.api_key.trim() || null,
        start_download: false,
      }),
    onSuccess: (_data, modelId) => {
      setRegisteredIds((prev) => new Set([...prev, modelId]))
      onProvisioned?.()
    },
  })

  const handleProviderChange = (provider) => {
    const preset = PROVIDER_PRESETS[provider] || PROVIDER_PRESETS.openai_compatible
    setConnection((prev) => ({
      ...prev,
      provider,
      base_url: preset.base_url || prev.base_url,
    }))
  }

  const setField = (key, value) => setConnection((prev) => ({ ...prev, [key]: value }))

  const loadRegisteredIds = async () => {
    try {
      const res = await listAdminModels({ modelClass: 'online_llm' })
      const ids = new Set((res.models || []).map((row) => row.repo_id))
      setRegisteredIds(ids)
      return ids
    } catch {
      return registeredIds
    }
  }

  const handleFetch = async (event) => {
    event.preventDefault()
    const baseUrl = connection.base_url.trim()
    if (!baseUrl) {
      setSearchError('Base URL is required.')
      return
    }
    setSearching(true)
    setSearchError('')
    setResults([])
    try {
      await loadRegisteredIds()
      const res = await fetchProviderModels({
        baseUrl,
        apiKey: connection.api_key.trim(),
      })
      if (!res.reachable) {
        setSearchError(res.error || 'Provider endpoint is not reachable.')
        return
      }
      setResults(res.models || [])
      if (!(res.models || []).length) {
        setSearchError('No models returned from this endpoint.')
      }
    } catch (err) {
      setSearchError(err?.message || 'Failed to fetch models from provider')
    } finally {
      setSearching(false)
    }
  }

  const handleRegister = async (modelId) => {
    setRegisteringId(modelId)
    setSearchError('')
    try {
      await registerMutation.mutateAsync(modelId)
    } catch (err) {
      setSearchError(err?.message || 'Failed to register model')
    } finally {
      setRegisteringId('')
    }
  }

  const needsApiKey = connection.provider !== 'openai_compatible' && connection.provider !== 'ollama'

  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-600">
        Connect to a provider endpoint and fetch available models live — same workflow as Hugging Face
        discover for offline models.
      </p>
      <form className="space-y-3 max-w-lg" onSubmit={handleFetch}>
        <div>
          <label htmlFor="llm-discover-provider" className="block text-sm font-medium text-slate-700 mb-1">
            Provider
          </label>
          <select
            id="llm-discover-provider"
            value={connection.provider}
            onChange={(e) => handleProviderChange(e.target.value)}
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            aria-label="LLM provider"
          >
            {Object.entries(PROVIDER_PRESETS).map(([id, preset]) => (
              <option key={id} value={id}>{preset.label}</option>
            ))}
          </select>
        </div>
        <div>
          <label htmlFor="llm-discover-base-url" className="block text-sm font-medium text-slate-700 mb-1">
            Base URL
          </label>
          <input
            id="llm-discover-base-url"
            value={connection.base_url}
            onChange={(e) => setField('base_url', e.target.value)}
            placeholder="https://api.openai.com/v1"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
          />
        </div>
        <div>
          <label htmlFor="llm-discover-api-key" className="block text-sm font-medium text-slate-700 mb-1">
            API key {needsApiKey ? '' : '(optional for local providers)'}
          </label>
          <input
            id="llm-discover-api-key"
            type="password"
            value={connection.api_key}
            onChange={(e) => setField('api_key', e.target.value)}
            placeholder="sk-…"
            className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
            autoComplete="off"
          />
        </div>
        <Button type="submit" disabled={searching || !connection.base_url.trim()}>
          {searching ? 'Fetching…' : 'Fetch models'}
        </Button>
      </form>
      {searchError && (
        <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3" role="alert">
          {searchError}
        </p>
      )}
      {!results.length && !searchError && (
        <p className="text-sm text-slate-500">
          Enter provider credentials and fetch models to register them in the catalog.
        </p>
      )}
      <ul className="border border-slate-200 rounded-xl bg-white divide-y divide-slate-100">
        {results.map((modelId) => {
          const registered = registeredIds.has(modelId)
          const isRegistering = registeringId === modelId
          let actionLabel = 'Register'
          if (registered) {
            actionLabel = 'Registered'
          } else if (isRegistering) {
            actionLabel = 'Registering…'
          }
          return (
            <li key={modelId} className="px-4 py-4 flex flex-col sm:flex-row sm:items-center gap-3">
              <div className="min-w-0 flex-1">
                <p className="font-medium text-slate-900 text-sm font-mono truncate">{modelId}</p>
              </div>
              <Button
                type="button"
                size="sm"
                disabled={registered || isRegistering}
                onClick={() => handleRegister(modelId)}
              >
                {actionLabel}
              </Button>
            </li>
          )
        })}
      </ul>
    </div>
  )
}

VendorOnlineLlmDiscover.propTypes = {
  onProvisioned: PropTypes.func,
}
