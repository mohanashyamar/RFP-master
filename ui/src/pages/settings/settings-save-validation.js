/** Pre-save validation for Settings page (keeps Settings.jsx complexity down). */

const KNOWN_LLM_PROVIDERS = new Set(['openai', 'anthropic', 'groq', 'gemini', 'ollama'])

const cfgLower = (cfg, key) => (cfg[key] || '').toLowerCase()

export const getAnswerGenerationDescription = (vendorPlatform) => {
  if (vendorPlatform) {
    return 'Default LLM for grounded answers across all organizations on this deployment.'
  }
  return 'Configure the LLM provider used for answer generation (BYOK).'
}

const validateLlmProvider = (cfg) => {
  const llmProvider = cfgLower(cfg, 'LLM_PROVIDER')
  if (!llmProvider) {
    return null
  }
  if (!KNOWN_LLM_PROVIDERS.has(llmProvider)) {
    return `Unknown LLM provider '${llmProvider}'. Supported: ${[...KNOWN_LLM_PROVIDERS].join(', ')}.`
  }
  return null
}

/**
 * @returns {string|null} Error message when invalid, else null.
 */
export const validateSettingsBeforeSave = (cfg) => validateLlmProvider(cfg)
