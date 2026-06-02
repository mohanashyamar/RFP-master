import PropTypes from 'prop-types'
import { createContext, useContext, useEffect, useMemo, useState } from 'react'

const STORAGE_KEY = 'org-structure-selected-node'

const OrganizationStructureContext = createContext(null)

export function OrganizationStructureProvider({ children }) {
  const [selectedNodeId, setSelectedNodeId] = useState(() => {
    try {
      return sessionStorage.getItem(STORAGE_KEY) || null
    } catch {
      return null
    }
  })

  useEffect(() => {
    try {
      if (selectedNodeId) sessionStorage.setItem(STORAGE_KEY, selectedNodeId)
      else sessionStorage.removeItem(STORAGE_KEY)
    } catch {
      /* ignore */
    }
  }, [selectedNodeId])

  const value = useMemo(
    () => ({ selectedNodeId, setSelectedNodeId }),
    [selectedNodeId],
  )

  return (
    <OrganizationStructureContext.Provider value={value}>
      {children}
    </OrganizationStructureContext.Provider>
  )
}

OrganizationStructureProvider.propTypes = {
  children: PropTypes.node.isRequired,
}

export function useOrganizationStructureSelection() {
  const ctx = useContext(OrganizationStructureContext)
  if (!ctx) {
    throw new Error('useOrganizationStructureSelection requires OrganizationStructureProvider')
  }
  return ctx
}
