import PropTypes from 'prop-types'
import { createContext, useContext, useState, useEffect, useCallback, useMemo } from 'react'
import { showDevInference } from '../lib/product-mode'
import {
  localStackLabel,
  activeIndexHint,
  productDeploymentSummary,
} from '../pages/settings/inference-stack'

const InferenceStackContext = createContext(null)

export function InferenceStackProvider({ children }) {
  const [cfg, setCfg] = useState({})
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState(null)

  const refreshConfig = useCallback(async () => {
    try {
      const r = await fetch('/api/config')
      if (!r.ok) throw new Error(`HTTP ${r.status}`)
      const data = await r.json()
      setCfg(data)
      setLoadError(null)
    } catch {
      setLoadError('Could not load configuration.')
    }
    setLoading(false)
  }, [])

  useEffect(() => {
    refreshConfig()
  }, [refreshConfig])

  const stackLabel = useMemo(() => {
    if (!showDevInference) {
      return productDeploymentSummary(cfg).title
    }
    return localStackLabel(cfg)
  }, [cfg])
  const indexHint = useMemo(
    () => (showDevInference ? activeIndexHint(cfg) : ''),
    [cfg],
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
  children: PropTypes.node.isRequired,
}

export function useInferenceStack() {
  const ctx = useContext(InferenceStackContext)
  if (!ctx) {
    throw new Error('useInferenceStack must be used within InferenceStackProvider')
  }
  return ctx
}
