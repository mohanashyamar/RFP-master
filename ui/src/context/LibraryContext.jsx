import PropTypes from 'prop-types'
import { createContext, useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { useOrg } from './OrgContext'

const LibraryContext = createContext(null)

export const LibraryProvider = ({ children }) => {
  const { activeOrgId } = useOrg()
  const [activeProjectId, setActiveProjectId] = useState('')
  const [activeProjectDisplayName, setActiveProjectDisplayName] = useState('')

  const setActiveLibrary = useCallback((projectId, displayName = '') => {
    setActiveProjectId(projectId || '')
    setActiveProjectDisplayName(displayName || projectId || '')
  }, [])

  const clearActiveLibrary = useCallback(() => {
    setActiveProjectId('')
    setActiveProjectDisplayName('')
  }, [])

  const prevOrgRef = useRef(activeOrgId)
  useEffect(() => {
    if (prevOrgRef.current && prevOrgRef.current !== activeOrgId) {
      clearActiveLibrary()
    }
    prevOrgRef.current = activeOrgId
  }, [activeOrgId, clearActiveLibrary])

  const value = useMemo(
    () => ({
      activeProjectId,
      activeProjectDisplayName,
      setActiveLibrary,
      clearActiveLibrary,
      activeOrgId,
    }),
    [activeProjectId, activeProjectDisplayName, setActiveLibrary, clearActiveLibrary, activeOrgId],
  )

  return <LibraryContext.Provider value={value}>{children}</LibraryContext.Provider>
}

LibraryProvider.propTypes = {
  children: PropTypes.node.isRequired,
}

export const useLibrary = () => {
  const ctx = useContext(LibraryContext)
  if (!ctx) {
    throw new Error('useLibrary must be used within LibraryProvider')
  }
  return ctx
}
