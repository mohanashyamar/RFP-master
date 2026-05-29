import PropTypes from 'prop-types'
import { useCallback, useEffect, useMemo, useState } from 'react'
import { useOrg } from '../../context/OrgContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { CORPUS_TAG_FIELDS } from '../../studio/copy'
import { getProject } from '../../studio/api'
import { StudioTryConnect } from '../studio/StudioTryConnect'

const emptyCorpusTags = () =>
  Object.fromEntries(CORPUS_TAG_FIELDS.map(({ key }) => [key, '']))

export const LibraryConnectTab = ({ projectId, displayName }) => {
  const { activeOrgId } = useOrg()
  const { data: structureData } = useWorkspaceStructure(activeOrgId)
  const scopeNodeId = useMemo(() => {
    if (!projectId) return null
    const nodes = structureData?.structure?.nodes || []
    const lib = nodes.find((n) => n.project_id === projectId)
    return lib?.parent_id ?? null
  }, [structureData, projectId])
  const [status, setStatus] = useState('ready')
  const [corpusTags, setCorpusTags] = useState(emptyCorpusTags)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')

  const refresh = useCallback(async () => {
    if (!projectId) return
    const data = await getProject(projectId)
    setStatus(data.status || 'ready')
    const tags = data.project?.corpus?.tags || {}
    setCorpusTags({
      ...emptyCorpusTags(),
      ...Object.fromEntries(CORPUS_TAG_FIELDS.map(({ key }) => [key, String(tags[key] || '')])),
    })
  }, [projectId])

  useEffect(() => {
    refresh().catch(() => {})
  }, [refresh])

  if (!projectId) {
    return <p className="text-sm text-slate-600">Select a library from the list.</p>
  }

  return (
    <div className="space-y-4">
      <p className="text-sm text-slate-600">
        Test search and connect assistants for <strong>{displayName || projectId}</strong>.
      </p>
      {error && <p className="text-sm text-red-700 bg-red-50 p-3 rounded-lg">{error}</p>}
      <StudioTryConnect
        projectId={projectId}
        scopeNodeId={scopeNodeId}
        status={status}
        corpusTags={corpusTags}
        busy={busy}
        setBusy={setBusy}
        setError={setError}
      />
    </div>
  )
}

LibraryConnectTab.propTypes = {
  displayName: PropTypes.string,
  projectId: PropTypes.string,
}
