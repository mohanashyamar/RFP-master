import { useCallback, useEffect, useMemo, useState } from 'react'
import PropTypes from 'prop-types'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { StudioFilesStep } from '../studio/StudioFilesStep'
import { StudioTryConnect } from '../studio/StudioTryConnect'
import { COPY, CORPUS_TAG_FIELDS, FILE_GROUPS } from '../../studio/copy'
import { applyProject, fetchCapabilities, getProject, updateProject } from '../../studio/api'
import { OperateGeneratePreview } from './OperateGeneratePreview'

const emptyCorpusTags = () =>
  Object.fromEntries(CORPUS_TAG_FIELDS.map(({ key }) => [key, '']))

export default function LibraryOperate({ projectId, displayName }) {
  const { data: structureData } = useWorkspaceStructure()
  const scopeNodeId = useMemo(() => {
    if (!projectId) return null
    const nodes = structureData?.structure?.nodes || []
    const lib = nodes.find((n) => n.project_id === projectId)
    return lib?.parent_id ?? null
  }, [structureData, projectId])
  const [extensions, setExtensions] = useState(() => FILE_GROUPS.flatMap((g) => g.extensions))
  const [corpusTags, setCorpusTags] = useState(emptyCorpusTags)
  const [enrichMetadata, setEnrichMetadata] = useState(false)
  const [canEnrich, setCanEnrich] = useState(false)
  const [generationEnabled, setGenerationEnabled] = useState(false)
  const [status, setStatus] = useState('ready')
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
    setEnrichMetadata(Boolean(data.project?.ingest?.enrich_metadata))
    setGenerationEnabled(Boolean(data.project?.generation?.enabled))
    const exts = data.project?.corpus?.allowed_extensions
    if (exts?.length) setExtensions(exts)
  }, [projectId])

  useEffect(() => {
    refresh().catch(() => {})
    fetchCapabilities()
      .then((cap) => setCanEnrich(Boolean(cap.llm_configured)))
      .catch(() => {})
  }, [refresh])

  const persistFilesManifest = async () => {
    if (!projectId) return
    const tags = Object.fromEntries(
      CORPUS_TAG_FIELDS.map(({ key }) => [key, (corpusTags[key] || '').trim()]),
    )
    await updateProject(projectId, {
      corpus: { allowed_extensions: extensions, tags },
      ingest: { enrich_metadata: enrichMetadata },
    })
  }

  const handleApply = async () => {
    if (!projectId) return
    setBusy(true)
    try {
      await applyProject(projectId)
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  if (!projectId) {
    return <p className="text-sm text-slate-600">Select a library to upload files and test search.</p>
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap gap-2 items-center">
        <h2 className="text-lg font-semibold text-slate-900">{displayName || projectId}</h2>
        <button
          type="button"
          disabled={busy}
          onClick={handleApply}
          className="ml-auto px-3 py-1.5 text-sm bg-slate-800 text-white rounded-lg disabled:opacity-50"
        >
          {COPY.applyCta}
        </button>
      </div>
      {error && <p className="text-sm text-red-700 bg-red-50 p-3 rounded-lg">{error}</p>}
      <StudioFilesStep
        projectId={projectId}
        extensions={extensions}
        onToggleExtension={(ext) =>
          setExtensions((prev) =>
            prev.includes(ext) ? prev.filter((x) => x !== ext) : [...prev, ext],
          )
        }
        corpusTags={corpusTags}
        onCorpusTagsChange={setCorpusTags}
        enrichMetadata={enrichMetadata}
        onEnrichMetadataChange={setEnrichMetadata}
        canEnrich={canEnrich}
        onPersistManifest={persistFilesManifest}
        onIndexed={refresh}
        onApplyFirst={handleApply}
      />
      <StudioTryConnect
        projectId={projectId}
        scopeNodeId={scopeNodeId}
        status={status}
        corpusTags={corpusTags}
        busy={busy}
        setBusy={setBusy}
        setError={setError}
      />
      <OperateGeneratePreview
        projectId={projectId}
        generationEnabled={generationEnabled}
        llmConfigured={canEnrich}
      />
    </div>
  )
}

LibraryOperate.propTypes = {
  displayName: PropTypes.string,
  projectId: PropTypes.string,
}
