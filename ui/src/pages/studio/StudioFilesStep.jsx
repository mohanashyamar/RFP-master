import PropTypes from 'prop-types'
import { useCallback, useEffect, useRef, useState } from 'react'
import { Link } from 'react-router-dom'
import { COPY, FILE_GROUPS } from '../../studio/copy'
import { IngestLogLine } from '../../studio/ingest-log'
import {
  cancelProjectIngest,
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
import { StudioCorpusTags } from './StudioCorpusTags'
import { useOrg } from '../../context/OrgContext'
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
  const pollRef = useRef(null)
  const inputRef = useRef(null)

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

  useEffect(() => {
    loadFiles()
    return () => clearInterval(pollRef.current)
  }, [loadFiles, projectId])

  useEffect(() => () => clearInterval(pollRef.current), [])

  const isIngestJobActive = (jobState) =>
    Boolean(
      jobState?.running
      || jobState?.status === 'queued'
      || jobState?.status === 'running',
    )

  const pollJob = () => {
    if (pollRef.current) return
    pollRef.current = setInterval(async () => {
      if (!projectId) return
      const d = await getProjectIngestJob(projectId)
      setJob(d)
      if (!isIngestJobActive(d)) {
        clearInterval(pollRef.current)
        pollRef.current = null
        loadFiles()
        if (d.status === 'done') {
          setBm25Warning(ingestBm25WarningFromJob(d))
          if (onIndexed) onIndexed()
        }
        if (d.status === 'cancelled') setBm25Warning(false)
        if (d.status === 'error' && d.logs?.length) {
          const last = d.logs[d.logs.length - 1]
          if (last.startsWith('ERROR:')) setError(last.replace(/^ERROR:\s*/, ''))
        }
      }
    }, 1500)
  }

  const handleUpload = async (fileList) => {
    if (!projectId || !fileList?.length) return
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
      const result = await startProjectIngest(projectId, cleanFirst, fmts, false)
      setJob({
        running: true,
        status: result.status || 'started',
        logs: [],
        progress: { phase: result.status === 'queued' ? 'queued' : 'init', completed: 0, total: 0 },
      })
      pollJob()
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
      pollJob()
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
      <p className="text-sm text-slate-600">{COPY.step3Hint}</p>
      {structureIncomplete && (
        <output className={`block text-sm border rounded-lg p-3 ${unplacedCopy.className}`}>
          <p className="font-medium">{unplacedCopy.title}</p>
          <p className="mt-1 opacity-90">{unplacedCopy.body}</p>
        </output>
      )}
      {FILE_GROUPS.map((group) => (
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
          <span className="text-slate-400" aria-hidden>{folderOpen ? '▾' : '▸'}</span>
        </button>
        {folderOpen && (
          <div className="p-4 space-y-2 border-t border-slate-200">
            <p className="text-xs text-slate-500">{COPY.folderSyncHint}</p>
            <input
              type="text"
              value={folderPath}
              onChange={(e) => setFolderPath(e.target.value)}
              placeholder="e.g. D:\incoming\rfp"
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
      <label
        htmlFor="studio-files-upload"
        className={`block border-2 border-dashed border-slate-300 rounded-xl p-6 text-center ${
          busy || !projectId ? 'opacity-50 pointer-events-none' : 'cursor-pointer'
        }`}
        onDragOver={(e) => e.preventDefault()}
        onDrop={(e) => {
          e.preventDefault()
          if (busy || !projectId) return
          handleUpload(e.dataTransfer.files)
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
      {pending.length > 0 && (
        <p className="text-sm text-slate-700">{pending.length} file(s) ready to index</p>
      )}
      {indexed.length > 0 && (
        <p className="text-sm text-emerald-700">{indexed.length} file(s) indexed</p>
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
                  <th className="text-right px-2 py-1">Remove</th>
                </tr>
              </thead>
              <tbody>
                {visibleFiles.map((file) => (
                  <tr key={`${file.name}:${file.status}`} className="border-b border-slate-100">
                    <td className="px-2 py-1">{file.name}</td>
                    <td className="px-2 py-1">{file.status}</td>
                    <td className="px-2 py-1 text-right">{file.chunk_count ?? '—'}</td>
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
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        </div>
      )}
      <IngestBm25Notice show={bm25Warning && !job?.running} />
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          disabled={busy || !projectId || pending.length === 0 || structureIncomplete}
          onClick={() => handleIndex(false)}
          className="px-4 py-2 bg-slate-800 text-white text-sm rounded-lg disabled:opacity-50"
        >
          Index now
        </button>
        {isIngestJobActive(job) && (
          <button
            type="button"
            disabled={busy}
            onClick={handleCancelIndex}
            className="px-4 py-2 border border-amber-300 text-amber-900 text-sm rounded-lg disabled:opacity-50"
          >
            Cancel ingest
          </button>
        )}
        <button
          type="button"
          disabled={busy || !projectId || isIngestJobActive(job) || structureIncomplete}
          onClick={() => handleIndex(true)}
          className="px-4 py-2 border border-slate-300 text-sm rounded-lg disabled:opacity-50"
        >
          Rebuild from scratch
        </button>
        <button
          type="button"
          disabled={busy || !inputRef.current?.files?.[0]}
          onClick={() => handlePreview(inputRef.current?.files?.[0])}
          className="px-4 py-2 border border-slate-300 text-sm rounded-lg disabled:opacity-50"
        >
          Preview sample passages
        </button>
      </div>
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
            {job?.status === 'queued' ? 'Indexing queued…' : 'Indexing in progress…'}
          </output>
          <IngestProgressBar progress={job.progress} />
        </div>
      )}
      {job?.logs?.length > 0 && (
        <pre className="text-xs bg-slate-900 text-slate-100 p-3 rounded-lg max-h-32 overflow-y-auto">
          {job.logs.slice(-12).map((line) => (
            <div key={line}><IngestLogLine line={line} /></div>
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
}
