import PropTypes from 'prop-types'
import { isStructureFloating, visibleDefaultTags } from './structure-floating'

const TYPE_LABELS = {
  organization: 'Organization',
  division: 'Division',
  team: 'Team',
  collection: 'Collection',
}

const formatSummary = (summary) => {
  if (!summary) return null
  if (summary.status === 'missing_manifest') return 'Library manifest missing'
  if (summary.status === 'indexed') {
    const chunks = summary.chunk_count ?? 0
    const when = summary.last_indexed
      ? new Date(summary.last_indexed).toLocaleString()
      : ''
    const suffix = when ? ' · ' + when : ''
    return String(chunks) + ' passages indexed' + suffix
  }
  return 'No documents indexed yet'
}

const formatReadPrincipals = (permissions) => {
  const readers = permissions?.read
  if (!Array.isArray(readers) || readers.length === 0) return ''
  return readers.map((item) => String(item).trim()).filter(Boolean).join(', ')
}

const parseReadPrincipals = (value) => {
  const readers = value
    .split(',')
    .map((item) => item.trim())
    .filter(Boolean)
  return readers.length ? { read: readers } : {}
}

export const StructureNodePanel = ({
  node,
  organization,
  storageProfileLabel,
  renameValue,
  onRenameChange,
  onRenameCommit,
  permissionsValue = '',
  onPermissionsChange,
  onPermissionsCommit,
  canEditPermissions = false,
  readOnly = false,
  busy,
  inheritedTags = [],
}) => {
  if (!node) {
    return (
      <div className="border border-dashed border-slate-300 rounded-lg p-6 text-sm text-slate-500">
        Select a node in the tree to view details or add children.
      </div>
    )
  }
  const summaryText = formatSummary(node.summary)
  const displayTags = visibleDefaultTags(node)
  const floating = node.type !== 'organization' && isStructureFloating(node)
  return (
    <div className="border border-slate-200 rounded-lg p-4 space-y-4 bg-white">
      <div className="flex items-center gap-2">
        <span className="text-xs font-medium uppercase tracking-wide text-indigo-700 bg-indigo-50 px-2 py-0.5 rounded">
          {TYPE_LABELS[node.type] || node.type}
        </span>
      </div>
      <label className="block text-sm font-medium text-slate-700" htmlFor="node-rename">
        Display name
      </label>
      <input
        id="node-rename"
        type="text"
        value={renameValue}
        disabled={busy || readOnly || node.type === 'organization'}
        onChange={(e) => onRenameChange(e.target.value)}
        onBlur={onRenameCommit}
        onKeyDown={(e) => {
          if (e.key === 'Enter') {
            e.preventDefault()
            onRenameCommit()
          }
        }}
        className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
      />
      {node.type === 'collection' && node.project_id && (
        <p className="text-sm text-slate-600">
          Documents stored in:{' '}
          <code className="text-xs bg-slate-100 px-1 rounded">projects/{node.project_id}/</code>
        </p>
      )}
      {summaryText && (
        <p className="text-sm text-slate-600">
          {summaryText}
        </p>
      )}
      {node.summary?.metadata_stale && (
        <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2 py-1.5">
          Chunk metadata may be stale after a structure change. Re-ingest this library or run
          re-tag from the organization home page before relying on strict filters.
        </p>
      )}
      {node.type === 'organization' && (
        <p className="text-xs text-slate-500 bg-slate-50 border border-slate-200 rounded-lg px-2 py-1.5">
          The organization root cannot be removed here. To delete this organization, use
          {' '}
          <span className="font-medium text-slate-700">Organizations → Delete</span>
          {' '}
          on the dashboard.
        </p>
      )}
      {node.type === 'organization' && organization && (
        <p className="text-sm text-slate-600">
          Organization: <strong>{organization.display_name}</strong>
        </p>
      )}
      {storageProfileLabel && (
        <p className="text-sm text-slate-600">
          Storage: {storageProfileLabel}
        </p>
      )}
      {floating && (
        <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-2 py-1.5">
          Not linked to a parent in the hierarchy. On the structure canvas, draw a connection from a
          valid parent (organization, division, or team) to place this node.
        </p>
      )}
      {inheritedTags.length > 0 && (
        <div>
          <p className="text-xs font-medium text-slate-500 mb-1">Inherited labels</p>
          <ul className="flex flex-wrap gap-1.5">
            {inheritedTags.map((tag) => (
              <li
                key={`${tag.from}-${tag.key}-${tag.value}`}
                className="text-xs bg-slate-100 text-slate-700 px-2 py-0.5 rounded-full"
                title={`From ${tag.from}`}
              >
                {tag.key}: {tag.value}
              </li>
            ))}
          </ul>
        </div>
      )}
      {Object.keys(displayTags).length > 0 && (
        <div>
          <p className="text-xs font-medium text-slate-500 mb-1">Default labels</p>
          <ul className="text-sm text-slate-700 space-y-0.5">
            {Object.entries(displayTags).map(([k, v]) => (
              <li key={k}>
                {k}: {v}
              </li>
            ))}
          </ul>
        </div>
      )}
      {node.type === 'collection' && canEditPermissions && (
        <div className="space-y-2 border-t border-slate-100 pt-3">
          <label className="block text-xs font-medium text-slate-500" htmlFor="node-readers">
            Read access (optional)
          </label>
          <input
            id="node-readers"
            type="text"
            value={permissionsValue}
            disabled={busy || readOnly}
            placeholder="alice, bob or public"
            onChange={(e) => onPermissionsChange?.(e.target.value)}
            onBlur={onPermissionsCommit}
            onKeyDown={(e) => {
              if (e.key === 'Enter') {
                e.preventDefault()
                onPermissionsCommit?.()
              }
            }}
            className="w-full border border-slate-300 rounded-lg px-3 py-2 text-sm"
          />
          <p className="text-xs text-slate-500">
            Comma-separated principals allowed to search this collection. Leave empty for open access.
          </p>
        </div>
      )}
      {node.type === 'collection' && !canEditPermissions && formatReadPrincipals(node.permissions) && (
        <div>
          <p className="text-xs font-medium text-slate-500 mb-1">Read access</p>
          <p className="text-sm text-slate-700">{formatReadPrincipals(node.permissions)}</p>
        </div>
      )}
    </div>
  )
}

StructureNodePanel.propTypes = {
  busy: PropTypes.bool,
  canEditPermissions: PropTypes.bool,
  inheritedTags: PropTypes.arrayOf(PropTypes.object),
  node: PropTypes.object,
  onPermissionsChange: PropTypes.func,
  onPermissionsCommit: PropTypes.func,
  onRenameChange: PropTypes.func,
  onRenameCommit: PropTypes.func,
  organization: PropTypes.object,
  permissionsValue: PropTypes.string,
  readOnly: PropTypes.bool,
  renameValue: PropTypes.string,
  storageProfileLabel: PropTypes.string,
}

export { formatReadPrincipals, parseReadPrincipals }
