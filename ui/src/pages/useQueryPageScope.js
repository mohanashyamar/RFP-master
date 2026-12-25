import { useEffect, useMemo, useState } from 'react'

export const useQueryPageScope = ({
  contextProjectId,
  urlNodeId,
  activeOrgId,
  structureData,
  libraries,
  searchParams,
  setSearchParams,
}) => {
  const [projectId, setProjectId] = useState('')
  const [scopeNodeId, setScopeNodeId] = useState('')
  const [useScope, setUseScope] = useState(false)

  const orgRootId = useMemo(() => {
    const nodes = structureData?.structure?.nodes || []
    return nodes.find((n) => n.type === 'organization')?.id || ''
  }, [structureData])

  useEffect(() => {
    if (contextProjectId && !projectId) {
      setProjectId(contextProjectId)
      setUseScope(false)
    }
  }, [contextProjectId, projectId])

  useEffect(() => {
    if (projectId || useScope || libraries.length !== 1) return
    const onlyLibrary = libraries[0]?.project_id
    if (onlyLibrary) setProjectId(onlyLibrary)
  }, [libraries, projectId, useScope])

  useEffect(() => {
    if (urlNodeId) {
      setScopeNodeId(urlNodeId)
      setUseScope(true)
      return
    }
    setScopeNodeId(orgRootId || '')
  }, [activeOrgId, orgRootId, urlNodeId])

  useEffect(() => {
    if (!projectId) return
    const valid = libraries.some((lib) => lib.project_id === projectId)
    if (!valid) {
      setProjectId('')
    }
  }, [activeOrgId, libraries, projectId])

  const handleScopeNodeChange = (nodeId) => {
    setScopeNodeId(nodeId)
    const next = new URLSearchParams(searchParams)
    if (nodeId) next.set('node', nodeId)
    else next.delete('node')
    setSearchParams(next, { replace: true })
  }

  return {
    projectId,
    setProjectId,
    scopeNodeId,
    useScope,
    setUseScope,
    handleScopeNodeChange,
  }
}
