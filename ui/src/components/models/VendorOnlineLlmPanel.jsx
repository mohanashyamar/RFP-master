import PropTypes from 'prop-types'
import { useState } from 'react'
import { useMutation, useQueryClient } from '@tanstack/react-query'
import { Button } from '../ui/button'
import { provisionModel } from '../../studio/model-catalog-api'

const EMPTY_FORM = {
  repo_id: '',
  display_name: '',
  provider_tag: 'openai',
  base_url: '',
  api_key: '',
}

export const VendorOnlineLlmPanel = ({ onProvisioned }) => {
  const queryClient = useQueryClient()
  const [form, setForm] = useState(EMPTY_FORM)
  const [formError, setFormError] = useState('')

  const provisionMutation = useMutation({
    mutationFn: () =>
      provisionModel({
        repo_id: form.repo_id.trim(),
        display_name: form.display_name.trim() || form.repo_id.trim(),
        model_class: 'online_llm',
        provider_tag: form.provider_tag.trim() || 'openai',
        base_url: form.base_url.trim() || null,
        api_key: form.api_key.trim() || null,
        start_download: false,
      }),
    onSuccess: () => {
      setForm(EMPTY_FORM)
      setFormError('')
      queryClient.invalidateQueries({ queryKey: ['admin-model-catalog'] })
      onProvisioned?.()
    },
    onError: (err) => {
      setFormError(err?.message || 'Failed to register online LLM')
    },
  })

  const setField = (key, value) => setForm((prev) => ({ ...prev, [key]: value }))

  const handleSubmit = (event) => {
    event.preventDefault()
    if (!form.repo_id.trim()) {
      setFormError('Model name / repo id is required.')
      return
    }
    setFormError('')
    provisionMutation.mutate()
  }

  return (
    <form className="space-y-4 max-w-lg" onSubmit={handleSubmit}>
      <p className="text-sm text-slate-600">
        Register an online LLM endpoint. Organizations select from active entries in Settings and the builder.
      </p>
      {formError && (
        <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3" role="alert">
          {formError}
        </p>
      )}
      <div>
        <label htmlFor="online-llm-repo" className="block text-sm font-medium text-slate-700 mb-1">
          Model ID
        </label>
        <input
          id="online-llm-repo"
          value={form.repo_id}
          onChange={(e) => setField('repo_id', e.target.value)}
          placeholder="gpt-4o"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
        />
      </div>
      <div>
        <label htmlFor="online-llm-label" className="block text-sm font-medium text-slate-700 mb-1">
          Display name
        </label>
        <input
          id="online-llm-label"
          value={form.display_name}
          onChange={(e) => setField('display_name', e.target.value)}
          placeholder="OpenAI GPT-4o"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
        />
      </div>
      <div>
        <label htmlFor="online-llm-provider" className="block text-sm font-medium text-slate-700 mb-1">
          Provider tag
        </label>
        <input
          id="online-llm-provider"
          value={form.provider_tag}
          onChange={(e) => setField('provider_tag', e.target.value)}
          placeholder="openai"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
        />
      </div>
      <div>
        <label htmlFor="online-llm-base-url" className="block text-sm font-medium text-slate-700 mb-1">
          Base URL
        </label>
        <input
          id="online-llm-base-url"
          value={form.base_url}
          onChange={(e) => setField('base_url', e.target.value)}
          placeholder="https://api.openai.com/v1"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
        />
      </div>
      <div>
        <label htmlFor="online-llm-api-key" className="block text-sm font-medium text-slate-700 mb-1">
          API key
        </label>
        <input
          id="online-llm-api-key"
          type="password"
          value={form.api_key}
          onChange={(e) => setField('api_key', e.target.value)}
          placeholder="sk-…"
          className="w-full rounded-lg border border-slate-300 px-3 py-2 text-sm font-mono"
          autoComplete="off"
        />
      </div>
      <Button type="submit" disabled={provisionMutation.isPending}>
        {provisionMutation.isPending ? 'Saving…' : 'Register & activate'}
      </Button>
    </form>
  )
}

VendorOnlineLlmPanel.propTypes = {
  onProvisioned: PropTypes.func,
}
