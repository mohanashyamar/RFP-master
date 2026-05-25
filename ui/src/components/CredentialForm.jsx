import PropTypes from 'prop-types'

export const PROVIDER_PRESETS = {
  openai: { label: 'OpenAI', base_url: 'https://api.openai.com/v1' },
  anthropic: { label: 'Anthropic', base_url: 'https://api.anthropic.com' },
  groq: { label: 'Groq', base_url: 'https://api.groq.com/openai/v1' },
  gemini: { label: 'Gemini', base_url: 'https://generativelanguage.googleapis.com/v1beta/openai/' },
  openai_compatible: { label: 'Custom (OpenAI-compatible)', base_url: '' },
}

export const defaultCredentialForm = () => ({
  label: '',
  provider: 'openai',
  api_key: '',
  base_url: PROVIDER_PRESETS.openai.base_url,
})

export const CredentialForm = ({ credForm, setCredForm, disabled, onSubmit, submitLabel = 'Add credential' }) => {
  const canSubmit = Boolean(credForm.label?.trim() && credForm.api_key?.trim())
  const handleProviderChange = (provider) => {
    const preset = PROVIDER_PRESETS[provider] || PROVIDER_PRESETS.openai_compatible
    setCredForm((f) => ({
      ...f,
      provider,
      base_url: preset.base_url || f.base_url,
    }))
  }

  return (
    <div className="space-y-2">
      <div className="grid gap-2 sm:grid-cols-2">
        <input
          placeholder="Label"
          className="border border-slate-300 rounded-lg px-2 py-1.5 text-sm"
          value={credForm.label}
          disabled={disabled}
          onChange={(e) => setCredForm((f) => ({ ...f, label: e.target.value }))}
        />
        <select
          className="border border-slate-300 rounded-lg px-2 py-1.5 text-sm"
          value={credForm.provider}
          disabled={disabled}
          onChange={(e) => handleProviderChange(e.target.value)}
          aria-label="Provider"
        >
          {Object.entries(PROVIDER_PRESETS).map(([id, preset]) => (
            <option key={id} value={id}>{preset.label}</option>
          ))}
        </select>
        <input
          placeholder="API key"
          type="password"
          className="border border-slate-300 rounded-lg px-2 py-1.5 text-sm sm:col-span-2"
          value={credForm.api_key}
          disabled={disabled}
          onChange={(e) => setCredForm((f) => ({ ...f, api_key: e.target.value }))}
        />
        <input
          placeholder="Base URL"
          className="border border-slate-300 rounded-lg px-2 py-1.5 text-sm sm:col-span-2"
          value={credForm.base_url}
          disabled={disabled}
          onChange={(e) => setCredForm((f) => ({ ...f, base_url: e.target.value }))}
        />
      </div>
      <button
        type="button"
        disabled={disabled || !canSubmit}
        onClick={onSubmit}
        aria-disabled={disabled || !canSubmit}
        className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg disabled:opacity-50"
      >
        {submitLabel}
      </button>
    </div>
  )
}

CredentialForm.propTypes = {
  credForm: PropTypes.object.isRequired,
  setCredForm: PropTypes.func.isRequired,
  disabled: PropTypes.bool,
  onSubmit: PropTypes.func.isRequired,
  submitLabel: PropTypes.string,
}
