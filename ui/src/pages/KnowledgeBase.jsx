import PropTypes from 'prop-types'
import { useState, useEffect, useRef, useCallback, useMemo } from 'react'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { emitBenchIngestDone } from '../bench/events'
import { useInferenceStack } from '../context/InferenceStackContext'
import { requestForm, requestJson } from '../lib/api-client'
import {
  ConfirmModal,
  FORMAT_META,
  IngestActions,
  IngestBm25Notice,
  IngestJobLog,
  StagedFilesPanel,
  UploadSection,
} from './knowledge-base-parts'
import { ingestBm25WarningFromJob } from '../lib/retrieval-status'
import {
  buildUploadedFileEntry,
  getToastClasses,
  normalizeIngestFiles,
  sortExtensions,
} from './knowledge-base-utils'

export default function KnowledgeBase({ playgroundMode = false }) {
  const ingestBase = playgroundMode ? '/api/bench/ingest' : '/api/ingest'
  const queryClient = useQueryClient()
  const { data: filesPayload, isLoading: loading, refetch: refetchFiles } = useQuery({
    queryKey: ['ingest-files', ingestBase],
    queryFn: () => requestJson(`${ingestBase}/files`),
  })
  const files = useMemo(
    () => normalizeIngestFiles(filesPayload?.files),
    [filesPayload],
  )
  const [selectedFmts, setSelectedFmts] = useState(new Set())
  const [job, setJob] = useState(null)
  const [confirmClean, setConfirmClean] = useState(false)
  const [confirmDelete, setConfirmDelete] = useState(null)
  const [toast, setToast] = useState(null)
  const [uploadBusy, setUploadBusy] = useState(false)
  const [dragOver, setDragOver] = useState(false)
  const [sweepRemovedSources, setSweepRemovedSources] = useState(false)
  const [bm25Warning, setBm25Warning] = useState(false)
  const { isCloudStack } = useInferenceStack()
  const logRef = useRef(null)
  const pollRef = useRef(null)
  const fileInputRef = useRef(null)

  useEffect(() => {
    if (logRef.current) logRef.current.scrollTop = logRef.current.scrollHeight
  }, [job?.logs])

  const showToast = useCallback((type, msg) => {
    setToast({ type, msg })
    setTimeout(() => setToast(null), 5000)
  }, [])

  const startPoll = useCallback(() => {
    if (pollRef.current) return
    pollRef.current = setInterval(async () => {
      try {
        const data = await requestJson(`${ingestBase}/job`)
        setJob(data)
        if (!data.running) {
          clearInterval(pollRef.current)
          pollRef.current = null
          refetchFiles()
          if (data.status === 'done') {
            setBm25Warning(ingestBm25WarningFromJob(data))
            showToast('success', 'Ingestion complete — knowledge base updated.')
            if (playgroundMode) emitBenchIngestDone()
          }
          if (data.status === 'error') showToast('error', 'Ingestion failed. See log for details.')
          if (data.status === 'cancelled') {
            showToast('success', 'Ingestion cancelled.')
            setBm25Warning(false)
          }
        }
      } catch {
        clearInterval(pollRef.current)
        pollRef.current = null
      }
    }, 1500)
  }, [ingestBase, playgroundMode, refetchFiles, showToast])

  useEffect(() => () => clearInterval(pollRef.current), [])

  const fileExtOk = useCallback((name) => {
    const index = name.lastIndexOf('.')
    if (index < 0) return false
    return Boolean(FORMAT_META[name.slice(index + 1).toLowerCase()])
  }, [])

  const uploadFilesList = useCallback(async (fileArray) => {
    const accepted = fileArray.filter((file) => fileExtOk(file.name))
    if (!accepted.length) {
      showToast('error', 'No supported documents selected (PDF, Office, CSV, TXT, HTML, MD, XML).')
      return
    }
    setUploadBusy(true)
    try {
      const formData = new FormData()
      accepted.forEach((file) => formData.append('files', file))
      const data = await requestForm(`${ingestBase}/upload`, formData)
      const names = (data.uploaded || []).map((upload) => upload.saved_as || upload.original_filename).join(', ')
      showToast('success', `Uploaded ${data.uploaded?.length || 0} file(s): ${names}`)
      if (playgroundMode && data.uploaded?.length) {
        queryClient.setQueryData(['ingest-files', ingestBase], (prev) => {
          const prevFiles = normalizeIngestFiles(prev?.files)
          const seen = new Set(prevFiles.map((file) => file.name))
          const added = data.uploaded
            .map(buildUploadedFileEntry)
            .filter((file) => !seen.has(file.name))
          return { files: [...prevFiles, ...added] }
        })
      } else {
        await refetchFiles()
      }
    } catch (err) {
      showToast('error', err.message || 'Cannot reach API. Is the server running?')
    } finally {
      setUploadBusy(false)
      if (fileInputRef.current) fileInputRef.current.value = ''
    }
  }, [fileExtOk, ingestBase, playgroundMode, queryClient, refetchFiles, showToast])

  const handlePickFilesClick = () => fileInputRef.current?.click()
  const handleFileInputChange = (event) => {
    if (event.target.files?.length) uploadFilesList(Array.from(event.target.files))
  }
  const handleDragOver = (event) => {
    event.preventDefault()
    event.stopPropagation()
    setDragOver(true)
  }
  const handleDragLeave = (event) => {
    event.preventDefault()
    event.stopPropagation()
    setDragOver(false)
  }
  const handleDrop = (event) => {
    event.preventDefault()
    event.stopPropagation()
    setDragOver(false)
    if (event.dataTransfer?.files?.length) uploadFilesList(Array.from(event.dataTransfer.files))
  }

  const handleCancelIngest = async () => {
    try {
      await requestJson(`${ingestBase}/cancel`, { method: 'POST' })
      showToast('success', 'Cancel requested — stopping after the current file…')
    } catch (err) {
      showToast('error', err.message || 'Could not cancel ingest.')
    }
  }

  const handleIngest = async () => {
    setBm25Warning(false)
    setJob({ running: true, status: 'running', logs: [], started_at: Date.now() / 1000 })
    try {
      await requestJson(`${ingestBase}/start`, {
        method: 'POST',
        body: JSON.stringify({
          clean_first: false,
          formats: selectedFmts.size > 0 ? [...selectedFmts] : null,
          sweep_removed_sources: sweepRemovedSources,
        }),
      })
    } catch (err) {
      showToast('error', err.message || 'Cannot reach API. Is the server running?')
      setJob(null)
      return
    }
    startPoll()
  }

  const handleDeleteConfirmed = async () => {
    const filename = confirmDelete
    setConfirmDelete(null)
    try {
      await requestJson(`${ingestBase}/files/${encodeURIComponent(filename)}`, { method: 'DELETE' })
      showToast('success', `Deleted "${filename}" from the index.`)
      refetchFiles()
    } catch (err) {
      showToast('error', err.message || 'Cannot reach API.')
    }
  }

  const handleClean = async () => {
    setConfirmClean(false)
    try {
      await requestJson(`${ingestBase}/clean`, { method: 'POST' })
      showToast('success', 'Database wiped. Upload files and ingest to rebuild.')
      setJob(null)
      refetchFiles()
    } catch (err) {
      showToast('error', err.message || 'Cannot reach API.')
    }
  }

  const uniqueExts = [...new Set(files.map((file) => file.ext))].sort(sortExtensions)
  const filteredFiles = selectedFmts.size === 0 ? files : files.filter((file) => selectedFmts.has(file.ext))
  const pendingCount = filteredFiles.filter((file) => file.status === 'pending').length
  const indexedCount = filteredFiles.filter((file) => file.status === 'indexed').length
  const isRunning = job?.running === true

  const toggleFmt = (ext) => setSelectedFmts((prev) => {
    const next = new Set(prev)
    if (next.has(ext)) next.delete(ext)
    else next.add(ext)
    return next
  })

  return (
    <div className="space-y-5">
      {playgroundMode && (
        <p className="text-xs text-slate-700 bg-slate-100 border border-slate-200 rounded-lg px-3 py-2">
          Playground corpus only — stored under <code className="text-xs">vector_db/_bench</code>.
          Production libraries are indexed in the product UI (Libraries → Operate).
        </p>
      )}
      {isCloudStack && !playgroundMode && (
        <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2">
          Ingest targets the <strong className="font-medium">cloud</strong> index only. Do not upload sensitive production documents while cloud mode is on.
        </p>
      )}

      {toast && (
        <div className={`fixed top-4 right-4 z-50 flex items-center gap-2 px-4 py-3 rounded-lg shadow-lg text-sm font-medium border ${getToastClasses(toast.type)}`}>
          <span>{toast.type === 'success' ? '✓' : '✕'}</span>
          {toast.msg}
        </div>
      )}

      {confirmClean && (
        <ConfirmModal
          message="This will permanently delete all indexed chunks, the BM25 index, and any staged uploads. Continue?"
          onConfirm={handleClean}
          onCancel={() => setConfirmClean(false)}
        />
      )}
      {confirmDelete && (
        <ConfirmModal
          message={`Remove "${confirmDelete}" from the knowledge base? This deletes all its indexed chunks.`}
          onConfirm={handleDeleteConfirmed}
          onCancel={() => setConfirmDelete(null)}
        />
      )}

      <UploadSection
        playgroundMode={playgroundMode}
        dragOver={dragOver}
        uploadBusy={uploadBusy}
        isRunning={isRunning}
        fileInputRef={fileInputRef}
        onDragOver={handleDragOver}
        onDragLeave={handleDragLeave}
        onDrop={handleDrop}
        onPickFiles={handlePickFilesClick}
        onFileInputChange={handleFileInputChange}
      />

      <StagedFilesPanel
        loading={loading}
        indexedCount={indexedCount}
        pendingCount={pendingCount}
        uniqueExts={uniqueExts}
        selectedFmts={selectedFmts}
        filteredFiles={filteredFiles}
        isRunning={isRunning}
        onRefresh={refetchFiles}
        onClearFilters={() => setSelectedFmts(new Set())}
        onToggleFormat={toggleFmt}
        onDeleteRequest={setConfirmDelete}
      />

      <IngestBm25Notice show={bm25Warning && !isRunning} />

      <IngestActions
        isRunning={isRunning}
        pendingCount={pendingCount}
        sweepRemovedSources={sweepRemovedSources}
        onSweepRemovedSourcesChange={setSweepRemovedSources}
        showSweepOption={!playgroundMode}
        onIngest={handleIngest}
        onCancel={playgroundMode ? undefined : handleCancelIngest}
        onWipe={() => setConfirmClean(true)}
      />

      <IngestJobLog job={job} logRef={logRef} onClose={() => { setJob(null); setBm25Warning(false) }} />
    </div>
  )
}

KnowledgeBase.propTypes = {
  playgroundMode: PropTypes.bool,
}
