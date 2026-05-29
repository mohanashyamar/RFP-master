/** Pre-save validation for Settings page (keeps Settings.jsx complexity down). */

const CLOUD_LLM_PROVIDERS = new Set(['openai', 'anthropic', 'groq', 'gemini'])

const isTruthyFlag = (cfg, key) => (cfg[key] || 'false').toLowerCase() === 'true'

const cfgLower = (cfg, key) => (cfg[key] || '').toLowerCase()

export const getAnswerGenerationDescription = (vendorPlatform, cloudOn) => {
  if (vendorPlatform) {
    return 'Default LLM for grounded answers across all organizations on this deployment.'
  }
  if (cloudOn) {
    return 'Cloud LLMs only — OpenAI, Anthropic, Groq, or Gemini.'
  }
  return 'Configure the LLM provider used for answer generation.'
}

const validateLlmProvider = (cfg, cloudOn) => {
  const llmProvider = cfgLower(cfg, 'LLM_PROVIDER')
  if (!llmProvider) {
    return null
  }
  if (cloudOn && llmProvider === 'ollama') {
    return 'Ollama is not allowed when cloud inference is enabled.'
  }
  if (!cloudOn && CLOUD_LLM_PROVIDERS.has(llmProvider)) {
    return 'Cloud LLM providers require cloud inference to be enabled. Use Ollama or leave LLM disabled.'
  }
  return null
}

const validateCloudEmbedRerank = (tirOn, embed, rerank) => {
  if (!tirOn && embed !== 'gemini') {
    return 'Cloud stack requires TIR or Gemini embedding.'
  }
  if (!tirOn && rerank === 'local') {
    return 'Cloud stack requires Gemini or Jina reranking (not local).'
  }
  return null
}

const validateCloudApiKeys = (cfg, tirOn, embed, rerank) => {
  if (tirOn && !cfg.TIR_API_KEY) {
    return 'TIR requires TIR_API_KEY.'
  }
  if (tirOn && !cfg.TIR_EMBED_URL) {
    return 'TIR requires TIR_EMBED_URL.'
  }
  if ((embed === 'gemini' || rerank === 'gemini') && !cfg.GEMINI_API_KEY) {
    return 'Gemini requires GEMINI_API_KEY.'
  }
  if (rerank === 'jina' && !cfg.JINA_API_KEY) {
    return 'Jina rerank requires JINA_API_KEY.'
  }
  return null
}

const validateCloudStack = (cfg) => {
  const tirOn = isTruthyFlag(cfg, 'TIR_ENABLED')
  const embed = cfgLower(cfg, 'EMBEDDING_PROVIDER')
  const rerank = cfgLower(cfg, 'RERANK_PROVIDER')
  return (
    validateCloudEmbedRerank(tirOn, embed, rerank)
    || validateCloudApiKeys(cfg, tirOn, embed, rerank)
  )
}

/**
 * @returns {string|null} Error message when invalid, else null.
 */
export const validateSettingsBeforeSave = (cfg) => {
  const cloudOn = isTruthyFlag(cfg, 'CLOUD_INFERENCE_ENABLED')
  const llmError = validateLlmProvider(cfg, cloudOn)
  if (llmError) {
    return llmError
  }
  if (!cloudOn) {
    return null
  }
  return validateCloudStack(cfg)
}
