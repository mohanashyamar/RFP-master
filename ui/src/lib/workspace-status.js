/** Workspace-level signals for product UI (no kernel imports). */

export const hasStaleMetadataInNodes = (nodes) =>
  (nodes || []).some((node) => Boolean(node.summary?.metadata_stale))

export const getStaleMetadataPresentation = () => ({
  tone: 'warning',
  title: 'Collection metadata may be stale',
  body: 'A structure change could not refresh all chunk tags. Re-ingest affected libraries or run a metadata retag before relying on strict filters.',
  className: 'text-amber-900 bg-amber-50 border-amber-200',
})
