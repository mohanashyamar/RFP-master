export function resolveIngestStatus(file) {
  if (typeof file.status === 'string') return file.status
  return file.indexed ? 'indexed' : 'pending'
}

export function normalizeIngestFiles(rows) {
  return (rows || []).map((file) => ({
    ...file,
    status: resolveIngestStatus(file),
  }))
}

export function pluralFiles(count) {
  const suffix = count === 1 ? '' : 's'
  return `${count} file${suffix}`
}

export function getToastClasses(type) {
  if (type === 'success') return 'bg-green-50 text-green-800 border-green-200'
  return 'bg-red-50 text-red-800 border-red-200'
}

export function formatAcceptExtensions(extensions) {
  return `.${extensions.replaceAll(',', ',.')}`
}

export function formatExtensionsList(extensions) {
  return extensions.replaceAll(',', ', ').toUpperCase()
}

export function formatFileSize(sizeKb) {
  if (sizeKb < 1024) return `${sizeKb} KB`
  return `${(sizeKb / 1024).toFixed(1)} MB`
}

export function getJobStatusText(job) {
  if (job.running) return 'Running…'
  if (job.status === 'done') return 'Done'
  if (job.status === 'error') return 'Error'
  if (job.status === 'cancelled') return 'Cancelled'
  if (job.status === 'cancelling') return 'Cancelling…'
  return 'Log'
}

export function getLogLineClassName(line) {
  if (/Incremental summary:/i.test(line)) return 'text-emerald-400'
  if (/Quarantined \d+ chunk/i.test(line)) return 'text-amber-400'
  if (line.includes('ERROR') || line.includes('error')) return 'text-red-400'
  if (line.includes('DONE') || line.includes('complete')) return 'text-green-400'
  if (line.includes('WARNING') || line.includes('Skipping')) return 'text-yellow-400'
  return 'text-slate-300'
}

export function logLineKey(line, index) {
  return `${index}-${line.slice(0, 48)}`
}

export function sortExtensions(a, b) {
  return a.localeCompare(b)
}

export function buildUploadedFileEntry(upload) {
  const name = upload.saved_as || upload.original_filename
  const ext = name.includes('.') ? name.slice(name.lastIndexOf('.') + 1).toLowerCase() : ''
  return {
    name,
    ext,
    size_kb: null,
    doc_hash: null,
    chunk_count: null,
    status: 'pending',
  }
}
