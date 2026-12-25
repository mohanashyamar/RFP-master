import PropTypes from 'prop-types'
import { useCallback, useEffect, useRef, useState } from 'react'
import { usePolling } from '../../hooks/usePolling'
import { Link } from 'react-router-dom'
import { COPY, FILE_GROUPS } from '../../studio/copy'
import { IngestLogLine } from '../../studio/ingest-log'
import {
  cancelProjectIngest,
  pauseProjectIngest,
  resumeProjectIngest,
  deleteProjectIngestFile,
  getProjectIngestJob,
  listIngestFiles,
  previewFile,
  startProjectIngest,
  syncFolderConnector,
  uploadIngestFiles,
} from '../../studio/api'
import { ConfirmModal, IngestBm25Notice } from '../knowledge-base-parts'
import { ingestBm25WarningFromJob } from '../../lib/retrieval-status'
import {
  getUnplacedStructurePresentation,
  isOrgStructureIncomplete,
} from '../../lib/workspace-status'
import { IngestProgressBar } from '../../components/IngestProgressBar'
import { ReindexRequiredBanner } from '../../components/ReindexRequiredBanner'
import { StudioCorpusTags } from './StudioCorpusTags'
import { useOrg } from '../../context/OrgContext'
import { getProjectReindexRequired } from '../../studio/org-ingest-api'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'

export const StudioFilesStep = ({
  projectId,
  extensions,
  onToggleExtension,
  onIndexed,
  onApplyFirst,
  corpusTags,
  onCorpusTagsChange,
  enrichMetadata,
  onEnrichMetadataChange,
  canEnrich,
  onPersistManifest,
  explorerHref = '',
  readOnly = false,
}) => {
  const { activeOrgId } = useOrg()
  const { data: structureData } = useWorkspaceStructure(activeOrgId)
  const structureIncomplete = isOrgStructureIncomplete(structureData)
  const unplacedCopy = getUnplacedStructurePresentation(structureData?.unplaced_count ?? 0)
  const [files, setFiles] = useState([])
  const [previews, setPreviews] = useState([])
  const [job, setJob] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [folderPath, setFolderPath] = useState('')
  const [folderOpen, setFolderOpen] = useState(false)
  const [bm25Warning, setBm25Warning] = useState(false)
  const [statusFilter, setStatusFilter] = useState('all')
  const [sourceQuery, setSourceQuery] = useState('')
  const [sortBy, setSortBy] = useState('source')
  const [confirmRemove, setConfirmRemove] = useState(null)
  const [sweepRemovedSources, setSweepRemovedSources] = useState(true)
  const [reindexRequired, setReindexRequired] = useState(false)
  const [previewFileChoice, setPreviewFileChoice] = useState(null)
  const jobRef = useRef(null)
  const inputRef = useRef(null)
  jobRef.current = job

  const isIngestJobActive = useCallback((jobState) =>
    Boolean(
      jobState?.running
      || jobState?.status === 'queued'
      || jobState?.status === 'running'
      || jobState?.status === 'pausing'
      || jobState?.status === 'cancelling',
    ), [])

  const refreshIngestJob = useCallback(async () => {
    if (!projectId) return null
    try {
      const snapshot = await getProjectIngestJob(projectId)
      setJob(snapshot)
      return snapshot
    } catch {
      return null
    }
  }, [projectId])

  const loadFiles = useCallback(async () => {
    if (!projectId) {
      setFiles([])
      return
    }
    try {
      const d = await listIngestFiles(projectId)
      setFiles(d.files || [])
    } catch {
      setFiles([])
    }
  }, [projectId])

  const refreshReindexFlag = useCallback(async () => {
    if (!activeOrgId || !projectId || readOnly) {
      setReindexRequired(false)
      return
    }
    try {
      const data = await getProjectReindexRequired(activeOrgId, projectId)
      setReindexRequired(Boolean(data.reindex_required))
    } catch {
      setReindexRequired(false)
    }
  }, [activeOrgId, projectId, readOnly])

  const handleJobCompletion = useCallback((snapshot) => {
    loadFiles()
    if (snapshot.status === 'done') {
      setBm25Warning(ingestBm25WarningFromJob(snapshot))
      if (onIndexed) onIndexed()
      refreshReindexFlag()
    }
    if (snapshot.status === 'partial') {
      refreshReindexFlag()
    }
    if (snapshot.status === 'cancelled' || snapshot.status === 'paused') setBm25Warning(false)
    if (snapshot.status === 'error' && snapshot.logs?.length) {
      const last = snapshot.logs[snapshot.logs.length - 1]
      if (last.startsWith('ERROR:')) setError(last.replace(/^ERROR:\s*/, ''))
    }
  }, [loadFiles, onIndexed, refreshReindexFlag])

  const pollIngestJob = useCallback(async () => {
    const snapshot = await refreshIngestJob()
    if (!snapshot || isIngestJobActive(snapshot)) return
    handleJobCompletion(snapshot)
  }, [refreshIngestJob, isIngestJobActive, handleJobCompletion])

  const pollingEnabled = isIngestJobActive(job)

  usePolling(
    pollIngestJob,
    1000,
    () => !isIngestJobActive(jobRef.current),
    pollingEnabled,
  )

  useEffect(() => {
    refreshReindexFlag()
  }, [refreshReindexFlag])

  useEffect(() => {
    loadFiles()
  }, [loadFiles, projectId, activeOrgId])

  useEffect(() => {
    if (!projectId) {
      setJob(null)
      return undefined
    }
    let cancelled = false
    getProjectIngestJob(projectId)
      .then((d) => {
        if (cancelled) return
        setJob(d)
      })
      .catch(() => {
        if (!cancelled) setJob(null)
      })
    return () => {
      cancelled = true
    }
  }, [projectId, activeOrgId])

  const handleUpload = async (fileList) => {
    if (readOnly || !projectId || !fileList?.length) return
    setPreviewFileChoice(fileList[0] || null)
    setBusy(true)
    setError('')
    try {
      if (onPersistManifest) await onPersistManifest()
      if (onApplyFirst) await onApplyFirst()
      await uploadIngestFiles(Array.from(fileList), projectId)
      await loadFiles()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handlePreview = async (file) => {
    if (!projectId || !file) return
    setBusy(true)
    setError('')
    try {
      const d = await previewFile(projectId, file)
      setPreviews(d.previews || [])
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleCancelIndex = async () => {
    if (!projectId) return
    setError('')
    try {
      await cancelProjectIngest(projectId)
    } catch (e) {
      setError(e.message)
    }
  }

  const handlePauseIndex = async () => {
    if (!projectId) return
    setError('')
    try {
      await pauseProjectIngest(projectId)
      await refreshIngestJob()
    } catch (e) {
      setError(e.message)
    }
  }

  const handleResumeIndex = async () => {
    if (!projectId || !job?.job_id) return
    setError('')
    try {
      await resumeProjectIngest(projectId, job.job_id)
      await refreshIngestJob()
    } catch (e) {
      setError(e.message)
    }
  }

  const handleIndex = async (cleanFirst = false) => {
    if (!projectId) return
    if (structureIncomplete) {
      setError(unplacedCopy.body)
      return
    }
    setBusy(true)
    setError('')
    setBm25Warning(false)
    try {
      if (onPersistManifest) await onPersistManifest()
      if (onApplyFirst) await onApplyFirst()
      const fmts = extensions.length ? extensions : null
      const result = await startProjectIngest(projectId, cleanFirst, fmts, sweepRemovedSources)
      setJob({
        running: true,
        status: result.status || 'started',
        logs: [],
        progress: { phase: result.status === 'queued' ? 'queued' : 'init', completed: 0, total: 0 },
      })
      await refreshIngestJob()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleRemoveConfirmed = async () => {
    const target = confirmRemove
    if (!projectId || !target?.name) return
    setConfirmRemove(null)
    setBusy(true)
    setError('')
    try {
      const result = await deleteProjectIngestFile(projectId, target.name)
      if (result.from === 'staging') {
        setFiles((prev) => prev.filter((file) => file.name !== target.name))
      }
      await loadFiles()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleFolderSync = async () => {
    if (!projectId || !folderPath.trim()) return
    setBusy(true)
    setError('')
    try {
      if (onPersistManifest) await onPersistManifest()
      if (onApplyFirst) await onApplyFirst()
      await syncFolderConnector(projectId, folderPath.trim(), false)
      await refreshIngestJob()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const pending = files.filter((f) => f.status === 'pending')
  const indexed = files.filter((f) => f.status === 'indexed')
  const visibleFiles = files
    .filter((file) => statusFilter === 'all' || file.status === statusFilter)
    .filter((file) => {
      const text = sourceQuery.trim().toLowerCase()
      if (!text) return true
      return String(file.name || '').toLowerCase().includes(text)
    })
    .sort((a, b) => {
      if (sortBy === 'status') return String(a.status || '').localeCompare(String(b.status || ''))
      if (sortBy === 'chunks') return Number(b.chunk_count || 0) - Number(a.chunk_count || 0)
      return String(a.name || '').localeCompare(String(b.name || ''))
    })

  return (
    <section className="space-y-4">
      <h2 className="text-lg font-semibold text-slate-900">{COPY.step3Title}</h2>
      <p className="text-sm text-slate-600">
        {readOnly ? 'Documents indexed in this library.' : COPY.step3Hint}
      </p>
      <ReindexRequiredBanner
        visible={!readOnly && reindexRequired && !isIngestJobActive(job)}
        onDismiss={() => setReindexRequired(false)}
      />
      {structureIncomplete && (
        <output className={`block text-sm border rounded-lg p-3 ${unplacedCopy.className}`}>
          <p className="font-medium">{unplacedCopy.title}</p>
          <p className="mt-1 opacity-90">{unplacedCopy.body}</p>
        </output>
      )}
      {readOnly ? null : FILE_GROUPS.map((group) => (
        <div key={group.id} className="border border-slate-200 rounded-lg p-4">
          <p className="font-medium text-slate-800 mb-2">{group.label}</p>
          <div className="flex flex-wrap gap-2">
            {group.extensions.map((ext) => (
              <label key={ext} className="inline-flex items-center gap-1 text-sm">
                <input
                  type="checkbox"
                  checked={extensions.includes(ext)}
                  onChange={() => onToggleExtension(ext)}
                />
                <span>.{ext}</span>
              </label>
            ))}
          </div>
        </div>
      ))}
      {readOnly ? null : (
        <>
          <p className="text-sm text-slate-600">{COPY.step3Prose}</p>
          <p className="text-sm text-slate-600">{COPY.step3Tabular}</p>
          <p className="text-sm text-slate-600">{COPY.step3Incremental}</p>
          <StudioCorpusTags
            tags={corpusTags}
            onChange={onCorpusTagsChange}
            enrichMetadata={enrichMetadata}
            onEnrichChange={onEnrichMetadataChange}
            canEnrich={canEnrich}
          />
          <div className="border border-slate-200 rounded-lg overflow-hidden">
            <button
              type="button"
              onClick={() => setFolderOpen((v) => !v)}
              className="w-full flex items-center justify-between px-4 py-3 text-sm font-medium text-slate-800 bg-slate-50 hover:bg-slate-100"
              aria-expanded={folderOpen}
            >
              {COPY.folderSyncTitle}
              <span className="text-slate-500" aria-hidden>{folderOpen ? '▾' : '▸'}</span>
            </button>
            {folderOpen && (
              <div className="p-4 space-y-2 border-t border-slate-200">
                <p className="text-xs text-slate-500">{COPY.folderSyncHint}</p>
                <input
                  type="text"
                  value={folderPath}
                  onChange={(e) => setFolderPath(e.target.value)}
                  placeholder="e.g. D:\incoming\documents"
                  className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
                  aria-label="Server folder path"
                />
                <button
                  type="button"
                  disabled={busy || !projectId || !folderPath.trim()}
                  onClick={handleFolderSync}
                  className="px-4 py-2 border border-slate-300 text-sm rounded-lg disabled:opacity-50"
                >
                  {COPY.folderSyncCta}
                </button>
              </div>
            )}
          </div>
        </>
      )}
      {readOnly ? (
        <p className="text-sm text-slate-600 bg-slate-50 border border-slate-200 rounded-lg p-3">
          This library is read-only. Open a document to read it.
        </p>
      ) : (
        <label
          htmlFor="studio-files-upload"
          className={`block border-2 border-dashed border-slate-300 rounded-xl p-6 text-center ${
            busy || !projectId ? 'opacity-50 pointer-events-none' : 'cursor-pointer'
          }`}
          onDragOver={(e) => e.preventDefault()}
          onDrop={(e) => {
            e.preventDefault()
            if (busy || !projectId) return
            void handleUpload(e.dataTransfer.files)
          }}
        >
          <input
            id="studio-files-upload"
            ref={inputRef}
            type="file"
            multiple
            disabled={busy || !projectId}
            className="hidden"
            onChange={(e) => handleUpload(e.target.files)}
          />
          <span className="inline-block px-4 py-2 bg-indigo-600 text-white text-sm font-medium rounded-lg hover:bg-indigo-700">
            Upload files
          </span>
          <p className="text-xs text-slate-500 mt-2">or drag and drop here</p>
        </label>
      )}
      {files.length === 0 && (
        <p className="text-sm text-slate-500 bg-slate-50 border border-slate-200 rounded-lg p-3">
          {readOnly
            ? 'No documents are available in this library yet.'
            : 'No documents yet. Upload files or sync a server folder, then index them to make search available.'}
        </p>
      )}
      {pending.length > 0 && (
        <p className="text-sm text-amber-800">
          {pending.length} {pending.length === 1 ? 'file' : 'files'} ready to index
        </p>
      )}
      {indexed.length > 0 && (
        <p className="text-sm text-emerald-700">
          {indexed.length} {indexed.length === 1 ? 'file' : 'files'} indexed
        </p>
      )}
      {explorerHref && (
        <div className="text-sm">
          <Link to={explorerHref} className="text-indigo-600 hover:underline">
            Open in Documents explorer
          </Link>
        </div>
      )}
      {files.length > 0 && (
        <div className="space-y-2 border border-slate-200 rounded-lg p-3">
          <div className="flex flex-wrap gap-2">
            <label className="text-xs text-slate-600">
              <span>Status</span>
              <select
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="ml-1 border border-slate-300 rounded px-1.5 py-0.5 text-xs"
              >
                <option value="all">All</option>
                <option value="indexed">Indexed</option>
                <option value="pending">Pending</option>
              </select>
            </label>
            <label className="text-xs text-slate-600">
              <span>Sort</span>
              <select
                value={sortBy}
                onChange={(e) => setSortBy(e.target.value)}
                className="ml-1 border border-slate-300 rounded px-1.5 py-0.5 text-xs"
              >
                <option value="source">Source</option>
                <option value="status">Status</option>
                <option value="chunks">Chunks</option>
              </select>
            </label>
            <label className="text-xs text-slate-600">
              <span>Source</span>
              <input
                type="text"
                value={sourceQuery}
                onChange={(e) => setSourceQuery(e.target.value)}
                placeholder="file name"
                className="ml-1 border border-slate-300 rounded px-1.5 py-0.5 text-xs"
              />
            </label>
          </div>
          <div className="max-h-48 overflow-y-auto border border-slate-200 rounded">
            <table className="w-full text-xs">
              <thead className="bg-slate-50 border-b border-slate-200">
                <tr>
                  <th className="text-left px-2 py-1">Source</th>
                  <th className="text-left px-2 py-1">Status</th>
                  <th className="text-right px-2 py-1">Chunks</th>
                  {readOnly ? null : <th className="text-right px-2 py-1">Remove</th>}
                </tr>
              </thead>
              <tbody>
                {visibleFiles.map((file) => (
                  <tr key={`${file.name}:${file.status}:${file.chunk_count ?? ''}:${file.size ?? ''}`} className="border-b border-slate-100">
                    <td className="px-2 py-1">{file.name}</td>
                    <td className="px-2 py-1">
                      <span
                        className={`inline-flex items-center rounded-full px-2 py-0.5 text-[11px] font-medium ${
                          file.status === 'indexed'
                            ? 'bg-emerald-50 text-emerald-700 ring-1 ring-emerald-200'
                            : 'bg-amber-50 text-amber-800 ring-1 ring-amber-200'
                        }`}
                      >
                        {file.status === 'indexed' ? 'Indexed' : 'Pending'}
                      </span>
                    </td>
                    <td className="px-2 py-1 text-right">{file.chunk_count ?? '—'}</td>
                    {readOnly ? null : (
                      <td className="px-2 py-1 text-right">
                        <button
                          type="button"
                          title={file.status === 'pending' ? 'Remove from upload queue' : 'Remove from index'}
                          disabled={busy || job?.running}
                          onClick={() => setConfirmRemove(file)}
                          className="text-red-700 hover:underline text-xs disabled:opacity-40"
                        >
                          Remove
                        </button>
                      </td>
                    )}
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      <IngestBm25Notice show={bm25Warning && !job?.running} />
      {readOnly ? null : (
        <label className="flex items-center gap-2 text-sm text-slate-600 cursor-pointer">
          <input
            type="checkbox"
            checked={sweepRemovedSources}
            disabled={busy || isIngestJobActive(job)}
            onChange={(e) => setSweepRemovedSources(e.target.checked)}
            className="rounded border-slate-300"
          />
          <span>Mirror uploads folder — remove indexed files no longer in uploads</span>
        </label>
      )}
      {readOnly ? null : (
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={readOnly || busy || !projectId || pending.length === 0 || structureIncomplete}
          onClick={() => handleIndex(false)}
          className="px-4 py-2 bg-slate-800 text-white text-sm rounded-lg disabled:opacity-50"
        >
          Index now
        </button>
        {isIngestJobActive(job) && job?.status !== 'pausing' && job?.status !== 'cancelling' && (
          <button
            type="button"
            disabled={readOnly || busy}
            onClick={handlePauseIndex}
            className="px-4 py-2 border border-slate-300 text-slate-800 text-sm rounded-lg disabled:opacity-50"
          >
            Pause ingest
          </button>
        )}
        {job?.status === 'paused' && job?.job_id && (
          <button
            type="button"
            disabled={readOnly || busy}
            onClick={handleResumeIndex}
            className="px-4 py-2 bg-indigo-600 text-white text-sm rounded-lg disabled:opacity-50"
          >
            Resume ingest
          </button>
        )}
        {job?.status === 'paused' && (
        <output className="block text-sm text-amber-800 font-medium">
          Indexing paused. Click Resume ingest to continue from the last checkpoint.
        </output>
      )}
      {isIngestJobActive(job) && (
          <button
            type="button"
            disabled={readOnly || busy || job?.status === 'cancelling'}
            onClick={handleCancelIndex}
            className="px-4 py-2 border border-amber-300 text-amber-900 text-sm rounded-lg disabled:opacity-50"
          >
            {job?.status === 'cancelling' ? 'Cancelling…' : 'Cancel ingest'}
          </button>
        )}
        <button
          type="button"
          disabled={readOnly || busy || !projectId || isIngestJobActive(job) || structureIncomplete}
          onClick={() => handleIndex(true)}
          className="px-4 py-2 border border-slate-300 text-sm rounded-lg disabled:opacity-50"
        >
          Rebuild from scratch
        </button>
        <button
          type="button"
          disabled={readOnly || busy || !previewFileChoice}
          onClick={() => handlePreview(previewFileChoice)}
          className="px-4 py-2 border border-slate-300 text-sm rounded-lg disabled:opacity-50"
        >
          Preview sample passages
        </button>
      </div>
      )}
      {previews.length > 0 && (
        <ul className="space-y-2 text-sm border border-slate-200 rounded-lg p-3">
          {previews.map((p) => (
            <li
              key={`${p.source}-${p.heading || 'passage'}-${p.passage?.slice(0, 48)}`}
              className="text-slate-700"
            >
              <span className="font-medium">{p.source}</span>
              {p.heading ? <span className="text-slate-500"> — {p.heading}</span> : null}
              <p className="mt-1 text-slate-600">{p.passage}</p>
            </li>
          ))}
        </ul>
      )}
      {isIngestJobActive(job) && (
        <div className="space-y-2">
          <output className="block text-sm text-indigo-700 font-medium">
            {job?.status === 'queued'
              ? 'Indexing queued…'
              : job?.status === 'pausing'
                ? 'Pausing ingest…'
                : job?.status === 'cancelling'
                  ? 'Cancelling ingest…'
                  : 'Indexing in progress…'}
          </output>
          <IngestProgressBar progress={job.progress} />
        </div>
      )}
      {(isIngestJobActive(job) || (job?.logs?.length ?? 0) > 0) && (
        <pre className="text-xs bg-slate-900 text-slate-100 p-3 rounded-lg max-h-64 overflow-y-auto">
          {(job?.logs || []).slice(-80).map((line, index) => (
            <div key={`${index}-${line.slice(0, 48)}`}><IngestLogLine line={line} /></div>
          ))}
        </pre>
      )}
      {error && <p className="text-sm text-red-700" role="alert">{error}</p>}
      {confirmRemove && (
        <ConfirmModal
          message={
            confirmRemove.status === 'pending'
              ? `Remove "${confirmRemove.name}" from the upload queue? It will not be indexed when you click Index now.`
              : `Remove "${confirmRemove.name}" from the search index? This deletes its indexed chunks.`
          }
          onConfirm={handleRemoveConfirmed}
          onCancel={() => setConfirmRemove(null)}
        />
      )}
    </section>
  )
}

StudioFilesStep.propTypes = {
  projectId: PropTypes.string,
  extensions: PropTypes.arrayOf(PropTypes.string),
  onToggleExtension: PropTypes.func,
  onIndexed: PropTypes.func,
  onApplyFirst: PropTypes.func,
  corpusTags: PropTypes.object,
  onCorpusTagsChange: PropTypes.func,
  enrichMetadata: PropTypes.bool,
  onEnrichMetadataChange: PropTypes.func,
  canEnrich: PropTypes.bool,
  onPersistManifest: PropTypes.func,
  explorerHref: PropTypes.string,
  readOnly: PropTypes.bool,
}
