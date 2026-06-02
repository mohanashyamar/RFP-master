/** Workspace-level signals for product UI (no kernel imports). */

export const hasStaleMetadataInNodes = (nodes) =>
  (nodes || []).some((node) => Boolean(node.summary?.metadata_stale))

export const getStaleMetadataPresentation = () => ({
  tone: 'warning',
  title: 'Collection metadata may be stale',
  body: 'A structure change could not refresh all chunk tags. Re-ingest affected libraries or run a metadata retag before relying on strict filters.',
  className: 'text-amber-900 bg-amber-50 border-amber-200',
})

export const isOrgStructureIncomplete = (structureData) =>
  (structureData?.unplaced_count ?? 0) > 0

export const getUnplacedStructurePresentation = (count = 0) => ({
  tone: 'warning',
  title: count === 1 ? '1 node needs placement' : `${count} nodes need placement`,
  body:
    'Connect every division, team, and collection under the organization before '
    + 'org-scoped query or ingest.',
  className: 'text-amber-900 bg-amber-50 border-amber-200',
})
