import PropTypes from 'prop-types'
import { IngestLogLine } from '../studio/ingest-log'
import {
  formatAcceptExtensions,
  formatExtensionsList,
  formatFileSize,
  getJobStatusText,
  getLogLineClassName,
  logLineKey,
  pluralFiles,
} from './knowledge-base-utils'

export const FORMAT_META = {
  pdf: { label: 'PDF', color: 'bg-red-100 text-red-700' },
  docx: { label: 'DOCX', color: 'bg-blue-100 text-blue-700' },
  doc: { label: 'DOC', color: 'bg-blue-100 text-blue-700' },
  xlsx: { label: 'XLSX', color: 'bg-green-100 text-green-700' },
  xls: { label: 'XLS', color: 'bg-green-100 text-green-700' },
  csv: { label: 'CSV', color: 'bg-green-100 text-green-700' },
  pptx: { label: 'PPTX', color: 'bg-orange-100 text-orange-700' },
  ppt: { label: 'PPT', color: 'bg-orange-100 text-orange-700' },
  txt: { label: 'TXT', color: 'bg-slate-100 text-slate-600' },
  md: { label: 'MD', color: 'bg-slate-100 text-slate-600' },
  html: { label: 'HTML', color: 'bg-purple-100 text-purple-700' },
  htm: { label: 'HTM', color: 'bg-purple-100 text-purple-700' },
  xml: { label: 'XML', color: 'bg-yellow-100 text-yellow-700' },
}

export const ACCEPT_EXTENSIONS = Object.keys(FORMAT_META).join(',')

export function FormatBadge({ ext }) {
  const meta = FORMAT_META[ext] || { label: ext.toUpperCase(), color: 'bg-slate-100 text-slate-500' }
  return (
    <span className={`inline-block text-xs font-medium px-1.5 py-0.5 rounded font-mono ${meta.color}`}>
      {meta.label}
    </span>
  )
}

FormatBadge.propTypes = {
  ext: PropTypes.string.isRequired,
}

export function ConfirmModal({ message, onConfirm, onCancel }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/30">
      <div className="bg-white rounded-xl shadow-xl p-6 max-w-sm w-full mx-4">
        <p className="text-sm text-slate-700 mb-5">{message}</p>
        <div className="flex justify-end gap-3">
          <button
            type="button"
            onClick={onCancel}
            className="px-4 py-2 text-sm text-slate-600 hover:text-slate-900 border border-slate-200 rounded-lg"
          >
            Cancel
          </button>
          <button
            type="button"
            onClick={onConfirm}
            className="px-4 py-2 text-sm font-medium text-white bg-red-600 hover:bg-red-700 rounded-lg"
          >
            Yes, delete it
          </button>
        </div>
      </div>
    </div>
  )
}

ConfirmModal.propTypes = {
  message: PropTypes.string.isRequired,
  onConfirm: PropTypes.func.isRequired,
  onCancel: PropTypes.func.isRequired,
}

function FileListBody({ loading, filteredFiles, isRunning, onDeleteRequest }) {
  if (loading) {
    return <div className="px-5 py-8 text-center text-sm text-slate-400">Loading…</div>
  }
  if (filteredFiles.length === 0) {
    return (
      <div className="px-5 py-8 text-center">
        <p className="text-sm text-slate-500">No files yet.</p>
        <p className="text-xs text-slate-400 mt-1">Upload documents above, then click Ingest.</p>
      </div>
    )
  }
  return (
    <ul className="divide-y divide-slate-100 max-h-72 overflow-y-auto">
      {filteredFiles.map((file) => (
        <li key={file.name} className="flex items-center gap-3 px-5 py-2.5">
          <svg className="w-4 h-4 text-slate-300 flex-shrink-0" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={1.5}>
            <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
          </svg>
          <span className="text-sm text-slate-700 flex-1 min-w-0 truncate">{file.name}</span>
          <FormatBadge ext={file.ext} />
          {file.size_kb != null && (
            <span className="text-xs text-slate-400 w-14 text-right flex-shrink-0">
              {formatFileSize(file.size_kb)}
            </span>
          )}
          {file.chunk_count != null && (
            <span className="text-xs text-slate-400 w-16 text-right flex-shrink-0">
              {file.chunk_count} chunks
            </span>
          )}
          <span
            className={`text-xs font-medium w-16 text-right flex-shrink-0 ${
              file.status === 'indexed' ? 'text-green-600' : 'text-amber-600'
            }`}
          >
            {file.status === 'indexed' ? '✓ indexed' : '● pending'}
          </span>
          <button
            type="button"
            onClick={() => onDeleteRequest(file.name)}
            disabled={isRunning}
            className="text-slate-300 hover:text-red-400 disabled:opacity-30 transition-colors flex-shrink-0"
            title="Remove"
          >
            <svg className="w-3.5 h-3.5" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </li>
      ))}
    </ul>
  )
}

FileListBody.propTypes = {
  loading: PropTypes.bool.isRequired,
  filteredFiles: PropTypes.arrayOf(PropTypes.object).isRequired,
  isRunning: PropTypes.bool.isRequired,
  onDeleteRequest: PropTypes.func.isRequired,
}

export function UploadSection({
  playgroundMode,
  dragOver,
  uploadBusy,
  isRunning,
  fileInputRef,
  onDragOver,
  onDragLeave,
  onDrop,
  onPickFiles,
  onFileInputChange,
}) {
  return (
    <div className="bg-white border border-slate-200 rounded-xl overflow-hidden">
      <div className="px-5 py-4 border-b border-slate-100">
        <h2 className="text-sm font-semibold text-slate-900">
          {playgroundMode ? 'Upload sample documents' : 'Upload documents'}
        </h2>
        <p className="text-xs text-slate-400 mt-0.5">
          Files are staged temporarily. Click <strong>Ingest</strong> to index the playground.
          Successful ingest removes staged files.
        </p>
      </div>
      <label
        htmlFor="kb-file-input"
        onDragOver={onDragOver}
        onDragLeave={onDragLeave}
        onDrop={onDrop}
        className={`mx-5 my-4 px-5 py-10 flex flex-col items-center justify-center gap-3 border-2 border-dashed rounded-lg transition-colors outline-none focus-within:ring-2 focus-within:ring-indigo-500 cursor-pointer ${
          dragOver ? 'border-indigo-400 bg-indigo-50/60' : 'border-slate-200 bg-slate-50/40'
        }`}
      >
        <input
          id="kb-file-input"
          ref={fileInputRef}
          type="file"
          multiple
          accept={formatAcceptExtensions(ACCEPT_EXTENSIONS)}
          className="sr-only"
          onChange={onFileInputChange}
        />
        <p className="text-sm text-slate-600 text-center">
          Drag and drop files here, or{' '}
          <button
            type="button"
            onClick={onPickFiles}
            disabled={uploadBusy || isRunning}
            className="text-indigo-600 font-medium hover:text-indigo-800 disabled:opacity-40"
          >
            browse
          </button>
        </p>
        <p className="text-xs text-slate-400">{formatExtensionsList(ACCEPT_EXTENSIONS)}</p>
        {uploadBusy && (
          <span className="text-xs text-indigo-600 flex items-center gap-2">
            <span className="w-3 h-3 border-2 border-indigo-300 border-t-indigo-600 rounded-full animate-spin" />
            <span>Uploading…</span>
          </span>
        )}
      </label>
    </div>
  )
}

UploadSection.propTypes = {
  playgroundMode: PropTypes.bool.isRequired,
  dragOver: PropTypes.bool.isRequired,
  uploadBusy: PropTypes.bool.isRequired,
  isRunning: PropTypes.bool.isRequired,
  fileInputRef: PropTypes.oneOfType([
    PropTypes.func,
    PropTypes.shape({ current: PropTypes.instanceOf(Element) }),
  ]).isRequired,
  onDragOver: PropTypes.func.isRequired,
  onDragLeave: PropTypes.func.isRequired,
  onDrop: PropTypes.func.isRequired,
  onPickFiles: PropTypes.func.isRequired,
  onFileInputChange: PropTypes.func.isRequired,
}

export function StagedFilesPanel({
  loading,
  indexedCount,
  pendingCount,
  uniqueExts,
  selectedFmts,
  filteredFiles,
  isRunning,
  onRefresh,
  onClearFilters,
  onToggleFormat,
  onDeleteRequest,
}) {
  return (
    <div className="bg-white border border-slate-200 rounded-xl">
      <div className="px-5 py-4 flex items-center justify-between border-b border-slate-100">
        <div>
          <h2 className="text-sm font-semibold text-slate-900">Staged and indexed files</h2>
          {!loading && (
            <p className="text-xs text-slate-400 mt-0.5">
              {indexedCount > 0 && <span>{indexedCount} indexed</span>}
              {indexedCount > 0 && pendingCount > 0 && ' · '}
              {pendingCount > 0 && <span className="text-amber-600 font-medium">{pendingCount} pending</span>}
              {indexedCount === 0 && pendingCount === 0 && 'No files yet'}
            </p>
          )}
        </div>
        <button
          type="button"
          onClick={onRefresh}
          disabled={loading}
          className="text-xs text-indigo-500 hover:text-indigo-700 disabled:opacity-40"
        >
          ↻ Refresh
        </button>
      </div>
      {uniqueExts.length > 0 && (
        <div className="px-5 py-3 flex items-center gap-2 flex-wrap border-b border-slate-100 bg-slate-50/50">
          <span className="text-xs text-slate-400 font-medium">Filter:</span>
          <button
            type="button"
            onClick={onClearFilters}
            className={`text-xs px-2.5 py-1 rounded-full border transition-colors ${
              selectedFmts.size === 0
                ? 'bg-indigo-600 text-white border-indigo-600'
                : 'bg-white text-slate-600 border-slate-200 hover:border-indigo-300'
            }`}
          >
            All
          </button>
          {uniqueExts.map((ext) => {
            const active = selectedFmts.has(ext)
            const meta = FORMAT_META[ext] || { label: ext.toUpperCase() }
            return (
              <button
                key={ext}
                type="button"
                onClick={() => onToggleFormat(ext)}
                className={`text-xs px-2.5 py-1 rounded-full border transition-colors ${
                  active
                    ? 'bg-indigo-600 text-white border-indigo-600'
                    : 'bg-white text-slate-600 border-slate-200 hover:border-indigo-300'
                }`}
              >
                {meta.label}
              </button>
            )
          })}
        </div>
      )}
      <FileListBody
        loading={loading}
        filteredFiles={filteredFiles}
        isRunning={isRunning}
        onDeleteRequest={onDeleteRequest}
      />
    </div>
  )
}

StagedFilesPanel.propTypes = {
  loading: PropTypes.bool.isRequired,
  indexedCount: PropTypes.number.isRequired,
  pendingCount: PropTypes.number.isRequired,
  uniqueExts: PropTypes.arrayOf(PropTypes.string).isRequired,
  selectedFmts: PropTypes.instanceOf(Set).isRequired,
  filteredFiles: PropTypes.arrayOf(PropTypes.object).isRequired,
  isRunning: PropTypes.bool.isRequired,
  onRefresh: PropTypes.func.isRequired,
  onClearFilters: PropTypes.func.isRequired,
  onToggleFormat: PropTypes.func.isRequired,
  onDeleteRequest: PropTypes.func.isRequired,
}

export function IngestBm25Notice({ show }) {
  if (!show) return null
  return (
    <output className="block text-sm text-sky-900 bg-sky-50 border border-sky-200 rounded-lg p-3">
      <p className="font-medium">Keyword index (BM25) was not built</p>
      <p className="mt-1 text-sky-800">
        Ingest finished but hybrid keyword ranking may be unavailable. Re-run ingest or restart the API if search quality seems low.
      </p>
    </output>
  )
}

IngestBm25Notice.propTypes = {
  show: PropTypes.bool.isRequired,
}

export function IngestJobLog({ job, logRef, onClose }) {
  if (!job) return null
  return (
    <div className="bg-slate-900 rounded-xl overflow-hidden">
      <div className="flex items-center justify-between px-4 py-2.5 border-b border-slate-700">
        <div className="flex items-center gap-2">
          {job.running && <span className="w-2 h-2 bg-green-400 rounded-full animate-pulse" />}
          {job.status === 'done' && <span className="w-2 h-2 bg-green-500 rounded-full" />}
          {job.status === 'error' && <span className="w-2 h-2 bg-red-500 rounded-full" />}
          <span className="text-xs font-medium text-slate-300">{getJobStatusText(job)}</span>
        </div>
        <button type="button" onClick={onClose} className="text-xs text-slate-500 hover:text-slate-300">
          ✕
        </button>
      </div>
      <div ref={logRef} className="p-4 h-56 overflow-y-auto font-mono text-xs text-slate-300 leading-relaxed space-y-0.5">
        {(job.logs || []).map((line, index) => (
          <div key={logLineKey(line, index)} className={getLogLineClassName(line)}>
            <IngestLogLine line={line} />
          </div>
        ))}
        {job.running && <div className="text-indigo-400 animate-pulse">▌</div>}
      </div>
    </div>
  )
}

IngestJobLog.propTypes = {
  job: PropTypes.shape({
    running: PropTypes.bool,
    status: PropTypes.string,
    logs: PropTypes.arrayOf(PropTypes.string),
  }),
  logRef: PropTypes.oneOfType([
    PropTypes.func,
    PropTypes.shape({ current: PropTypes.instanceOf(Element) }),
  ]).isRequired,
  onClose: PropTypes.func.isRequired,
}

export function IngestActions({
  isRunning,
  pendingCount,
  onIngest,
  onCancel,
  onWipe,
  sweepRemovedSources = false,
  onSweepRemovedSourcesChange,
  showSweepOption = false,
}) {
  const pendingHint = pendingCount > 0
    ? `${pluralFiles(pendingCount)} ready to ingest`
    : 'Upload files above to get started'

  return (
    <div className="flex flex-wrap items-center gap-3">
      <button
        type="button"
        onClick={onIngest}
        disabled={isRunning || pendingCount === 0}
        className="px-5 py-2.5 bg-indigo-600 text-white text-sm font-medium rounded-lg hover:bg-indigo-700 disabled:opacity-40 transition-colors flex items-center gap-2"
      >
        {isRunning ? (
          <>
            <span className="w-3.5 h-3.5 border-2 border-white/30 border-t-white rounded-full animate-spin" />
            <span>Ingesting…</span>
          </>
        ) : (
          <>
            <span>↑ Ingest</span>
            {pendingCount > 0 && (
              <span className="bg-white/20 text-xs px-1.5 py-0.5 rounded-full">
                {pluralFiles(pendingCount)}
              </span>
            )}
          </>
        )}
      </button>
      {isRunning && onCancel && (
        <button
          type="button"
          onClick={onCancel}
          className="px-5 py-2.5 bg-white text-amber-800 text-sm font-medium rounded-lg border border-amber-200 hover:bg-amber-50 transition-colors"
        >
          Cancel ingest
        </button>
      )}
      <button
        type="button"
        onClick={onWipe}
        disabled={isRunning}
        className="px-5 py-2.5 bg-white text-red-600 text-sm font-medium rounded-lg border border-red-200 hover:bg-red-50 disabled:opacity-40 transition-colors"
      >
        ✕ Wipe Index
      </button>
      {showSweepOption && onSweepRemovedSourcesChange && (
        <label className="flex items-center gap-2 text-xs text-slate-600 cursor-pointer">
          <input
            type="checkbox"
            checked={sweepRemovedSources}
            disabled={isRunning}
            onChange={(e) => onSweepRemovedSourcesChange(e.target.checked)}
            className="rounded border-slate-300"
          />
          <span>Remove indexed files not in this upload batch</span>
        </label>
      )}
      <p className="text-xs text-slate-400 ml-1 w-full sm:w-auto">{pendingHint}</p>
    </div>
  )
}

IngestActions.propTypes = {
  isRunning: PropTypes.bool.isRequired,
  pendingCount: PropTypes.number.isRequired,
  onIngest: PropTypes.func.isRequired,
  onCancel: PropTypes.func,
  onWipe: PropTypes.func.isRequired,
  sweepRemovedSources: PropTypes.bool,
  onSweepRemovedSourcesChange: PropTypes.func,
  showSweepOption: PropTypes.bool,
}
