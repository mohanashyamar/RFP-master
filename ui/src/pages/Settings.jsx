import PropTypes from 'prop-types'
import { useState, useEffect, useRef } from 'react'
import { showDevInference } from '../lib/product-mode'
import { useInferenceStack } from '../context/InferenceStackContext'
import { buildSavePayloadDirty } from './settings/settings-keys'
import { toast } from 'sonner'
import { Card, Label, Input, Select } from './settings/settings-ui'
import { LocalInferencePanel } from './settings/LocalInferencePanel'
import { InferenceStackBanner } from './settings/InferenceStackBanner'
import { RetrievalSettingsCard } from './settings/RetrievalSettingsCard'
import { SETTINGS_NAV_EVENT, consumePendingSwitchToLocal } from './settings/settings-navigation'
import { applyLocalStackPreset } from './settings/inference-presets'
import {
  getAnswerGenerationDescription,
  validateSettingsBeforeSave,
} from './settings/settings-save-validation'

const PROVIDER_HINTS = {
  openai:    { model: 'gpt-4o',                    baseUrl: '' },
  anthropic: { model: 'claude-opus-4-7',            baseUrl: '' },
  groq:      { model: 'llama-3.3-70b-versatile',   baseUrl: '' },
  gemini:    { model: 'gemini-1.5-flash',           baseUrl: '' },
  ollama:    { model: 'llama3.2',                   baseUrl: 'http://localhost:11434' },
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
    if (consumePendingSwitchToLocal()) {
      setCfg((prev) => applyLocalStackPreset(prev))
    }
  }, [])

  useEffect(() => {
    const onSettingsNav = (e) => {
      if (e.detail?.expandRetrieval) setExpandRetrieval(true)
      if (e.detail?.switchToLocal) {
        setCfg((prev) => applyLocalStackPreset(prev))
      }
      if (e.detail?.openInferenceStack) {
        stackRef.current?.scrollIntoView({ behavior: 'smooth', block: 'start' })
      }
    }
    globalThis.addEventListener(SETTINGS_NAV_EVENT, onSettingsNav)
    return () => globalThis.removeEventListener(SETTINGS_NAV_EVENT, onSettingsNav)
  }, [])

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

  const handleProviderChange = (provider) => {
    const hint = PROVIDER_HINTS[provider]
    setCfg(prev => ({
      ...prev,
      LLM_PROVIDER: provider,
      LLM_MODEL: prev.LLM_MODEL || (hint?.model ?? ''),
      LLM_BASE_URL: prev.LLM_BASE_URL || (hint?.baseUrl ?? ''),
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
      const r = await fetch('/api/config', {
        method: 'PUT',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ updates: buildSavePayloadDirty(cfg, baselineCfg) }),
      })
      if (r.ok) {
        const data = await r.json()
        setSaveInfo(data)
        setBaselineCfg(prev => ({ ...prev, ...cfg }))
        await refreshConfig()
        if (data.restart_required) {
          setRestartRequired(true)
          toast.success( `Settings saved — restart required (${(data.restart_required_keys || []).join(', ') || 'model settings'}).`)
        } else if (data.reingest_recommended) {
          toast.success( data.applied_live
            ? 'Settings saved and applied live. Re-run ingest for chunk changes to take effect.'
            : 'Settings saved. Re-run ingest for chunk changes to take effect.')
        } else if (data.applied_live) {
          toast.success( 'Settings saved and applied live.')
        } else if ((data.changed_keys || []).length === 0) {
          toast.success( 'No changes to save.')
        } else {
          toast.success( 'Settings saved.')
        }
      } else {
        const err = await r.json().catch(() => ({}))
        toast.error( err.detail || 'Save failed.')
      }
    } catch {
      toast.error( 'Cannot reach API. Is the server running?')
    }
    setSaving(false)
  }

  const handleRestart = async (scope = 'api') => {
    if (saving) return
    setRestarting(true)
    const restartEndpoint = scope === 'all' ? '/api/config/restart-all' : '/api/config/restart'
    await fetch(restartEndpoint, { method: 'POST' }).catch(() => {})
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
        const r = await fetch('/api/health')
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
      <div className="flex items-center gap-2 text-slate-400 text-sm py-12 justify-center">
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
  const llmProviderOptions = [
    { value: '', label: 'Disabled (search only)' },
    { value: 'openai', label: 'OpenAI' },
    { value: 'anthropic', label: 'Anthropic' },
    { value: 'groq', label: 'Groq' },
    { value: 'gemini', label: 'Google Gemini' },
    { value: 'ollama', label: 'Ollama (local)' },
  ]
  const showBaseUrl = provider === 'ollama' || cfg.LLM_BASE_URL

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
          {saveInfo.reingest_recommended && (
            <p className="text-xs text-indigo-700 mt-1">
              Re-ingest recommended: {(saveInfo.reingest_recommended_keys || []).join(', ')}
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
          <Card title="Inference stack" description="On-server BGE embeddings and CrossEncoder rerank.">
            <LocalInferencePanel cfg={cfg} setCfg={setCfg} set={set} />
          </Card>
        </div>
      )}

      <Card
        title="Answer generation"
        description={getAnswerGenerationDescription(vendorPlatform)}
      >
        <div className="space-y-4">
          <div className="grid grid-cols-2 gap-4">
            <div>
              <Label>Provider</Label>
              <Select
                value={provider}
                onChange={handleProviderChange}
                options={llmProviderOptions}
              />
            </div>
            <div>
              <Label>Model</Label>
              <Input value={cfg.LLM_MODEL} onChange={v => set('LLM_MODEL', v)}
                placeholder={PROVIDER_HINTS[provider]?.model || 'model-name'} />
            </div>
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
                placeholder={PROVIDER_HINTS[provider]?.baseUrl || 'https://…'} monospace />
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
        <p className="text-xs text-slate-400 self-center">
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
