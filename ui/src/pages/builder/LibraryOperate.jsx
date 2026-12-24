import { useCallback, useEffect, useMemo, useState } from 'react'
import PropTypes from 'prop-types'
import { useQueryClient } from '@tanstack/react-query'
import { useOrg } from '../../context/OrgContext'
import { useOrgRole } from '../../hooks/useOrgRole'
import { useTenantRoutes } from '../../hooks/useTenantRoutes'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { StudioFilesStep } from '../studio/StudioFilesStep'
import { StudioTryConnect } from '../studio/StudioTryConnect'
import { CORPUS_TAG_FIELDS, FILE_GROUPS } from '../../studio/copy'
import { ProjectStatusBadge } from '../../components/ProjectStatusBadge'
import {
  fetchCapabilities,
  getProject,
  getProjectRuntimeStatus,
  startProject,
  stopProject,
  updateProject,
} from '../../studio/api'
import { getLibraryDesign, saveLibraryDesign } from '../../studio/builder-api'
import { OperateGeneratePreview } from './OperateGeneratePreview'

const emptyCorpusTags = () =>
  Object.fromEntries(CORPUS_TAG_FIELDS.map(({ key }) => [key, '']))

export default function LibraryOperate({ projectId, displayName, includeConnect = true }) {
  const routes = useTenantRoutes()
  const queryClient = useQueryClient()
  const { activeOrgId } = useOrg()
  const { canWrite } = useOrgRole(activeOrgId)
  const ingestReadOnly = !canWrite
  const { data: structureData } = useWorkspaceStructure(activeOrgId)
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
  const [runtimeRunning, setRuntimeRunning] = useState(false)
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

  const refreshRuntime = useCallback(async () => {
    if (!projectId) return
    try {
      const rt = await getProjectRuntimeStatus(projectId)
      setRuntimeRunning(Boolean(rt.running))
    } catch {
      setRuntimeRunning(false)
    }
  }, [projectId])

  useEffect(() => {
    if (!activeOrgId || !projectId) return
    refresh().catch(() => {})
    refreshRuntime().catch(() => {})
    fetchCapabilities()
      .then((cap) => setCanEnrich(Boolean(cap.llm_configured)))
      .catch(() => {})
  }, [activeOrgId, projectId, refresh, refreshRuntime])

  const persistFilesManifest = async () => {
    if (!projectId) return
    const tags = Object.fromEntries(
      CORPUS_TAG_FIELDS.map(({ key }) => [key, (corpusTags[key] || '').trim()]),
    )
    await updateProject(projectId, {
      corpus: { allowed_extensions: extensions, tags },
      ingest: { enrich_metadata: enrichMetadata },
    })
    // Compile saved Pipeline tab (embedding/rerank/chunking) into kb.project.yaml before ingest.
    const { design } = await getLibraryDesign(projectId)
    if (design) {
      await saveLibraryDesign(
        projectId,
        { ...design, project_id: projectId, canvas: design.canvas || { nodes: [], edges: [] } },
        true,
      )
    }
  }

  const handleStart = async () => {
    if (!projectId) return
    setBusy(true)
    setError('')
    try {
      await startProject(projectId)
      await refreshRuntime()
      await queryClient.invalidateQueries({ queryKey: ['organizations'] })
      await queryClient.invalidateQueries({ queryKey: ['projects-list'] })
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleStop = async () => {
    if (!projectId) return
    setBusy(true)
    setError('')
    try {
      await stopProject(projectId)
      await refreshRuntime()
      await queryClient.invalidateQueries({ queryKey: ['organizations'] })
      await queryClient.invalidateQueries({ queryKey: ['projects-list'] })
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
        <ProjectStatusBadge status={runtimeRunning ? 'running' : 'stopped'} />
        <span className="text-xs text-slate-500">
          {ingestReadOnly
            ? 'This library is available for search. Pipeline and indexing stay with an administrator.'
            : 'Pipeline tab: choose embedding/rerank and Save. Indexing applies the compiled manifest (including your model). Start warms this library in memory.'}
        </span>
        {ingestReadOnly ? null : runtimeRunning ? (
          <button
            type="button"
            disabled={busy}
            onClick={handleStop}
            title="Unload this library from memory (warm cache)"
            className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg disabled:opacity-50"
          >
            Stop
          </button>
        ) : (
          <button
            type="button"
            disabled={busy}
            onClick={handleStart}
            title="Preload this library in memory for faster per-library queries"
            className="px-3 py-1.5 text-sm border border-emerald-600 text-emerald-800 rounded-lg disabled:opacity-50"
          >
            Start
          </button>
        )}
      </div>
      {error && <p className="text-sm text-red-700 bg-red-50 p-3 rounded-lg">{error}</p>}
      {ingestReadOnly && (
        <p className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2">
          Document upload and indexing are read-only for your role.
        </p>
      )}
      <StudioFilesStep
        projectId={projectId}
        readOnly={ingestReadOnly}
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
        explorerHref={routes.documentsWithProject(projectId)}
      />
      {includeConnect && (
        <StudioTryConnect
          projectId={projectId}
          scopeNodeId={scopeNodeId}
          status={status}
          corpusTags={corpusTags}
          busy={busy}
          setBusy={setBusy}
          setError={setError}
        />
      )}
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
  includeConnect: PropTypes.bool,
  projectId: PropTypes.string,
}
