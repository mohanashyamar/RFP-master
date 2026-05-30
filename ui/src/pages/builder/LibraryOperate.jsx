import { useCallback, useEffect, useMemo, useState } from 'react'
import PropTypes from 'prop-types'
import { useQueryClient } from '@tanstack/react-query'
import { useOrg } from '../../context/OrgContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { StudioFilesStep } from '../studio/StudioFilesStep'
import { StudioTryConnect } from '../studio/StudioTryConnect'
import { COPY, CORPUS_TAG_FIELDS, FILE_GROUPS } from '../../studio/copy'
import { ProjectStatusBadge } from '../../components/ProjectStatusBadge'
import {
  applyProject,
  fetchCapabilities,
  getProject,
  getProjectRuntimeStatus,
  startProject,
  stopProject,
  updateProject,
} from '../../studio/api'
import { OperateGeneratePreview } from './OperateGeneratePreview'

const emptyCorpusTags = () =>
  Object.fromEntries(CORPUS_TAG_FIELDS.map(({ key }) => [key, '']))

export default function LibraryOperate({ projectId, displayName, includeConnect = true }) {
  const queryClient = useQueryClient()
  const { activeOrgId } = useOrg()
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
          This library only. Use organization Start on the dashboard to warm every collection at once.
        </span>
        {runtimeRunning ? (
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
        <button
          type="button"
          disabled={busy}
          onClick={handleApply}
          title="Apply library configuration and activate runtime for this project"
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
        explorerHref={`/app/documents?filter_project_id=${encodeURIComponent(projectId)}`}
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
