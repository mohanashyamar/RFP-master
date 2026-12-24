import PropTypes from 'prop-types'
import { createContext, useContext, useState, useEffect, useCallback, useMemo } from 'react'
import { useAuth } from './AuthContext'
import { requestJson } from '../lib/api-client'
import { showDevInference } from '../lib/product-mode'

const InferenceStackContext = createContext(null)

function modelSummaryLabel(cfg) {
  const embed = cfg?.EMBEDDING_MODEL || '—'
  const rerank = cfg?.RERANKER_MODEL || '—'
  const embedShort = embed.split('/').pop() || embed
  const rerankShort = rerank.split('/').pop() || rerank
  return `${embedShort} · ${rerankShort}`
}

export function InferenceStackProvider({ children }) {
  const { isAuthenticated, isLoading: authLoading, user } = useAuth()
  const [cfg, setCfg] = useState({})
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(null)
  const canReadConfig = Boolean(isAuthenticated && user?.is_platform_admin)

  const refreshConfig = useCallback(async () => {
    if (!canReadConfig) {
      setCfg({})
      setLoadError(null)
      setLoading(false)
      return
    }
    try {
      const data = await requestJson('/api/config')
      setCfg(data)
      setLoadError(null)
    } catch {
      setLoadError('Could not load configuration.')
    }
    setLoading(false)
  }, [canReadConfig])

  useEffect(() => {
    if (authLoading) return
    refreshConfig()
  }, [authLoading, refreshConfig])

  const stackLabel = useMemo(() => {
    if (!showDevInference) {
      return 'Model-server inference'
    }
    return modelSummaryLabel(cfg)
  }, [cfg])
  const indexHint = useMemo(
    () => (showDevInference ? 'Index: vector_db / smartd_kb' : ''),
    [],
  )

  const value = useMemo(
    () => ({
      cfg,
      loading,
      loadError,
      stackLabel,
      indexHint,
      refreshConfig,
    }),
    [cfg, loading, loadError, stackLabel, indexHint, refreshConfig],
  )

  return (
    <InferenceStackContext.Provider value={value}>
      {children}
    </InferenceStackContext.Provider>
  )
}

InferenceStackProvider.propTypes = {
  children: PropTypes.node,
}

export function useInferenceStack() {
  const ctx = useContext(InferenceStackContext)
  if (!ctx) {
    throw new Error('useInferenceStack must be used within InferenceStackProvider')
  }
  return ctx
}
