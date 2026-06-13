export const isQueryActionDisabled = ({
  kbReady,
  busy,
  query,
  useScope,
  projectId,
  scopeNodeId,
  orgStructureIncomplete,
}) => {
  if (!kbReady || busy || !query.trim()) {
    return true
  }
  if (!useScope && !projectId) {
    return true
  }
  return useScope && (!scopeNodeId || orgStructureIncomplete)
}
