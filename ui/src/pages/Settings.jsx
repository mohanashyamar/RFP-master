import PropTypes from 'prop-types'
import { useState, useEffect, useRef } from 'react'
import { useQuery } from '@tanstack/react-query'
import { showDevInference } from '../lib/product-mode'
import { useInferenceStack } from '../context/InferenceStackContext'
import { buildSavePayloadDirty } from './settings/settings-keys'
import { toast } from 'sonner'
import { Card, Label, Input, Select } from './settings/settings-ui'
import { LocalInferencePanel } from './settings/LocalInferencePanel'
import { InferenceStackBanner } from './settings/InferenceStackBanner'
import { RetrievalSettingsCard } from './settings/RetrievalSettingsCard'
import { VectorBackendSettingsCard } from './settings/VectorBackendSelector'
import { getActiveOrgId } from '../lib/active-org-id'
import { SETTINGS_NAV_EVENT, consumePendingSwitchToLocal } from './settings/settings-navigation'
import {
  getAnswerGenerationDescription,
  validateSettingsBeforeSave,
} from './settings/settings-save-validation'
import { listActiveModels, formatModelDropdownLabel } from '../studio/model-catalog-api'
import { fetchWithAuthRetry, requestJson } from '../lib/api-client'

async function applyCatalogModelDefaults(prev, orgId = null) {
  const resolvedOrgId = orgId || getActiveOrgId() || null
  const [embedRes, rerankRes] = await Promise.all([
    listActiveModels('offline_embedding', resolvedOrgId),
    listActiveModels('offline_reranking', resolvedOrgId),
  ])
  const embed = embedRes.models?.[0]
  const rerank = rerankRes.models?.[0]
  if (!embed || !rerank) {
    throw new Error('No active embedding/reranker models in catalog')
  }
  return {
    ...prev,
    EMBEDDING_MODEL: embed.repo_id,
    RERANKER_MODEL: rerank.repo_id,
    EMBEDDING_QUERY_FAMILY: embed.query_style || embed.embedding_family || 'plain',
  }
}

export default function Settings({ variant = 'dev' }) {
  const vendorPlatform = variant === 'vendor'
  const showDevStack = !vendorPlatform && showDevInference
  const {
    cfg: contextCfg,
    loading: contextLoading,
    loadError: contextLoadError,
    refreshConfig,
  } = useInferenceStack()
  const stackRef = useRef(null)
  const [cfg, setCfg]                   = useState({})
  const [baselineCfg, setBaselineCfg]   = useState({})
  const [loading, setLoading]           = useState(true)
  const [loadError, setLoadError]       = useState(null)
  const [saving, setSaving]             = useState(false)
  const [expandRetrieval, setExpandRetrieval] = useState(false)
  const [restartRequired, setRestartRequired] = useState(false)
  const [restarting, setRestarting]     = useState(false)
  const [saveInfo, setSaveInfo] = useState(null)

  useEffect(() => {
    if (!consumePendingSwitchToLocal()) return
    const base = Object.keys(contextCfg).length ? contextCfg : cfg
    applyCatalogModelDefaults(base).then(setCfg).catch((err) => {
      toast.error(err?.message || 'Failed to load catalog models')
    })
  }, [contextCfg])

  useEffect(() => {
    const onSettingsNav = (e) => {
      if (e.detail?.expandRetrieval) setExpandRetrieval(true)
      if (e.detail?.switchToLocal) {
        applyCatalogModelDefaults(cfg).then(setCfg).catch((err) => {
          toast.error(err?.message || 'Failed to load catalog models')
        })
      }
      if (e.detail?.openInferenceStack) {
        stackRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }
    }
    globalThis.addEventListener(SETTINGS_NAV_EVENT, onSettingsNav)
    return () => globalThis.removeEventListener(SETTINGS_NAV_EVENT, onSettingsNav)
  }, [cfg])

  useEffect(() => {
    if (contextLoading) return
    if (contextLoadError) {
      setLoadError(contextLoadError)
      setLoading(false)
      return
    }
    if (contextCfg && Object.keys(contextCfg).length > 0) {
      setCfg(contextCfg)
      setBaselineCfg(contextCfg)
      setLoadError(null)
    }
    setLoading(false)
  }, [contextLoading, contextLoadError, contextCfg])

  const set = (key, val) => setCfg(prev => ({ ...prev, [key]: val }))

  const activeOrgId = getActiveOrgId()

  const { data: onlineLlmData } = useQuery({
    queryKey: ['models', 'online_llm', activeOrgId || ''],
    queryFn: () => listActiveModels('online_llm', activeOrgId || null),
    staleTime: 60_000,
  })
  const onlineLlms = onlineLlmData?.models || []

  const handleLlmSelection = (repoId) => {
    if (!repoId) {
      setCfg((prev) => ({
        ...prev,
        LLM_PROVIDER: '',
        LLM_MODEL: '',
        LLM_BASE_URL: '',
      }))
      return
    }
    const selected = onlineLlms.find((row) => row.repo_id === repoId)
    setCfg((prev) => ({
      ...prev,
      LLM_PROVIDER: selected?.provider_tag || prev.LLM_PROVIDER || 'openai',
      LLM_MODEL: repoId,
      LLM_BASE_URL: prev.LLM_BASE_URL || '',
    }))
  }

  const handleSave = async () => {
    const validationError = validateSettingsBeforeSave(cfg)
    if (validationError) {
      toast.error(validationError)
      return
    }
    setSaving(true)
    try {
      const data = await requestJson('/api/config', {
        method: 'PUT',
        body: JSON.stringify({ updates: buildSavePayloadDirty(cfg, baselineCfg) }),
      })
      setSaveInfo(data)
      setBaselineCfg(prev => ({ ...prev, ...cfg }))
      await refreshConfig()
      if (data.restart_required) {
        setRestartRequired(true)
        toast.success(`Settings saved — restart required (${(data.restart_required_keys || []).join(', ') || 'model settings'}).`)
      } else if (data.applied_live) {
        toast.success('Settings saved and applied live.')
      } else if ((data.changed_keys || []).length === 0) {
        toast.success('No changes to save.')
      } else {
        toast.success('Settings saved.')
      }
    } catch (err) {
      toast.error(err?.message || 'Cannot reach API. Is the server running?')
    }
    setSaving(false)
  }

  const handleRestart = async (scope = 'api') => {
    if (saving) return
    setRestarting(true)
    const restartEndpoint = scope === 'all' ? '/api/config/restart-all' : '/api/config/restart'
    await fetchWithAuthRetry({ url: restartEndpoint, init: { method: 'POST' }, includeJson: false }).catch(() => {})
    let attempts = 0
    const poll = setInterval(async () => {
      attempts++
      if (attempts > 30) {
        clearInterval(poll)
        setRestarting(false)
        toast.error( 'Services did not come back in time — check app.py output.')
        return
      }
      try {
        const r = await fetchWithAuthRetry({ url: '/api/health/live', includeJson: false })
        if (r.ok) {
          clearInterval(poll)
          setRestarting(false)
          setRestartRequired(false)
          await refreshConfig()
          toast.success( scope === 'all' ? 'API + MCP restart requested and API is back.' : 'API restarted with new settings.')
        }
      } catch { /* still starting */ }
    }, 2000)
  }

  if (loading) {
    return (
      <div className="flex items-center gap-2 text-slate-500 text-sm py-12 justify-center">
        <div className="w-4 h-4 border-2 border-slate-200 border-t-indigo-500 rounded-full animate-spin" />
        Loading settings…
      </div>
    )
  }

  if (loadError || !cfg || Object.keys(cfg).length === 0) {
    return (
      <div className="bg-red-50 border border-red-200 rounded-xl px-5 py-4 text-sm text-red-800">
        {loadError || 'No configuration loaded.'}
      </div>
    )
  }

  const provider = cfg.LLM_PROVIDER || ''
  const selectedLlm = onlineLlms.find((row) => row.repo_id === (cfg.LLM_MODEL || ''))
  const llmProviderOptions = [
    { value: '', label: 'Disabled (search only)' },
    ...onlineLlms.map((row) => ({
      value: row.repo_id,
      label: formatModelDropdownLabel({
        id: row.repo_id,
        label: row.display_name || row.repo_id,
        requires_org_credential: row.requires_org_credential,
        org_connected: row.org_connected,
        needs_connection: row.requires_org_credential && !row.org_connected,
      }),
    })),
  ]
  const showBaseUrl = provider === 'ollama' || cfg.LLM_BASE_URL
  const modelPlaceholder = selectedLlm?.display_name || cfg.LLM_MODEL || 'model-name'
  const baseUrlPlaceholder = provider === 'ollama' ? 'http://localhost:11434' : 'https://…'

  return (
    <div className="space-y-5">
      {restartRequired && !restarting && (
        <div className="bg-amber-50 border border-amber-200 rounded-xl px-5 py-4 flex items-center justify-between">
          <div>
            <p className="text-sm font-semibold text-amber-800">Restart required</p>
            <p className="text-xs text-amber-600 mt-0.5">
              Model/backend changes take effect after the API restarts.
            </p>
          </div>
          <div className="flex items-center gap-2">
            <button
              onClick={() => handleRestart('api')}
              disabled={saving || restarting}
              className="px-4 py-2 bg-amber-600 text-white text-sm font-medium rounded-lg hover:bg-amber-700 transition-colors whitespace-nowrap disabled:opacity-50"
            >
              Restart API
            </button>
            <button
              onClick={() => handleRestart('all')}
              disabled={saving || restarting}
              className="px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-lg hover:bg-indigo-700 transition-colors whitespace-nowrap disabled:opacity-50"
            >
              Restart API + MCP
            </button>
          </div>
        </div>
      )}

      {saveInfo && (
        <div className="bg-slate-50 border border-slate-200 rounded-xl px-5 py-4">
          <p className="text-sm font-semibold text-slate-800">Last save result</p>
          <p className="text-xs text-slate-600 mt-1">
            Changed keys: {(saveInfo.changed_keys || []).join(', ') || 'None'}
          </p>
          {saveInfo.applied_live && (
            <p className="text-xs text-emerald-700 mt-1">Applied live (no restart needed).</p>
          )}
          {saveInfo.restart_required && (
            <p className="text-xs text-amber-700 mt-1">
              Restart required keys: {(saveInfo.restart_required_keys || []).join(', ')}
            </p>
          )}
        </div>
      )}

      {restarting && (
        <div className="bg-indigo-50 border border-indigo-200 rounded-xl px-5 py-4 flex items-center gap-3">
          <div className="w-4 h-4 border-2 border-indigo-200 border-t-indigo-500 rounded-full animate-spin flex-shrink-0" />
          <div>
            <p className="text-sm font-semibold text-indigo-800">Restarting API…</p>
          </div>
        </div>
      )}

      {showDevStack && <InferenceStackBanner cfg={cfg} className="mb-1" forceDev />}

      {showDevStack && (
        <div ref={stackRef} id="inference-stack-card" className="scroll-mt-24">
          <Card title="Inference stack" description="Local model-server or Jina Cloud for embeddings and rerank.">
            <LocalInferencePanel cfg={cfg} setCfg={setCfg} />
          </Card>
        </div>
      )}

      <Card
        title="Answer generation"
        description={getAnswerGenerationDescription(vendorPlatform)}
      >
        <div className="space-y-4">
          {!onlineLlms.length && (
            <p className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
              No online LLMs are currently available. Contact your platform administrator to register models.
            </p>
          )}
          <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
            <div>
              <Label>Answer model</Label>
              <Select
                value={cfg.LLM_MODEL || ''}
                onChange={handleLlmSelection}
                options={llmProviderOptions}
              />
            </div>
            <div>
              <Label>Provider tag</Label>
              <Input value={provider} onChange={v => set('LLM_PROVIDER', v)}
                placeholder="openai" />
            </div>
          </div>
          <div>
            <Label>Model</Label>
            <Input value={cfg.LLM_MODEL} onChange={v => set('LLM_MODEL', v)}
              placeholder={modelPlaceholder} />
          </div>
          <div>
            <Label>{provider === 'ollama' ? 'API Key (not required)' : 'API Key'}</Label>
            <Input type="password" value={cfg.LLM_API_KEY} onChange={v => set('LLM_API_KEY', v)}
              placeholder={provider === 'ollama' ? 'Leave empty for local Ollama' : 'sk-…'} monospace />
          </div>
          {showBaseUrl && (
            <div>
              <Label hint="optional override">Base URL</Label>
              <Input value={cfg.LLM_BASE_URL} onChange={v => set('LLM_BASE_URL', v)}
                placeholder={baseUrlPlaceholder} monospace />
            </div>
          )}
          <div>
            <Label hint="max completion tokens">Max output tokens (generate)</Label>
            <Input
              type="number"
              value={cfg.LLM_MAX_OUTPUT_TOKENS ?? '8192'}
              onChange={v => set('LLM_MAX_OUTPUT_TOKENS', v)}
              step="512"
              min="256"
              max="200000"
            />
          </div>
        </div>
      </Card>

      <RetrievalSettingsCard
        cfg={cfg}
        setCfg={setCfg}
        set={set}
        defaultExpanded={expandRetrieval}
      />

      {showDevStack && (
        <VectorBackendSettingsCard orgId={getActiveOrgId()} onMigrationComplete={refreshConfig} />
      )}

      {showDevStack && (
        <Card
          title="Vector index"
          description="Local mode uses vector_db and the collection name below."
        >
          <div className="grid grid-cols-2 gap-4">
            <div>
              <Label>Collection name</Label>
              <Input value={cfg.COLLECTION_NAME} onChange={v => set('COLLECTION_NAME', v)}
                placeholder="smartd_kb" />
            </div>
          </div>
        </Card>
      )}

      <div className="flex justify-end gap-3 pt-1 pb-6">
        <p className="text-xs text-slate-500 self-center">
          {restartRequired ? 'Restart required — use buttons above.' : 'Settings from this page are written to .env'}
        </p>
        <button
          onClick={handleSave}
          disabled={saving}
          className="px-5 py-2.5 bg-indigo-600 text-white text-sm font-medium rounded-lg hover:bg-indigo-700 disabled:opacity-50 transition-colors"
        >
          {saving ? 'Saving…' : 'Save Settings'}
        </button>
      </div>
    </div>
  )
}

Settings.propTypes = {
  variant: PropTypes.oneOf(['dev', 'vendor']),
}
