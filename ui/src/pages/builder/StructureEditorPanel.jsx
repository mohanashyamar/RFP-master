import PropTypes from 'prop-types'
import { useEffect, useMemo, useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { COPY } from '../../studio/copy'
import { useOrg } from '../../context/OrgContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { useStructureMutations } from '../../hooks/useStructureMutations'
import { useOrgRole } from '../../hooks/useOrgRole'
import {
  formatReadPrincipals,
  parseReadPrincipals,
  StructureNodePanel,
} from '../studio/StructureNodePanel'
import { StructureToolbar } from '../studio/StructureToolbar'
import { StructureTree } from '../studio/StructureTree'
import { buildNodesById, collectInheritedTags, findNodePath } from '../studio/structure-utils'
import { AddStructureNodeDialog } from './AddStructureNodeDialog'
import { DeleteNodeDialog } from './DeleteNodeDialog'
import { DuplicateLibraryDialog } from './DuplicateLibraryDialog'

export const StructureEditorPanel = ({
  compact = false,
  showHeader = true,
  selectedNodeId: selectedNodeIdProp,
  onSelectNode: onSelectNodeProp,
  onCollectionSelect,
  onStructurePath,
  storageProfileLabel,
  busy: externalBusy,
  setBusy,
  setError,
}) => {
  const [internalSelectedId, setInternalSelectedId] = useState(null)
  const selectedNodeId = selectedNodeIdProp ?? internalSelectedId
  const onSelectNode = onSelectNodeProp ?? setInternalSelectedId

  const { activeOrgId } = useOrg()
  const { canManageStructure, canManageMembers } = useOrgRole(activeOrgId)
  const { data, isLoading, error: loadError } = useWorkspaceStructure(activeOrgId)
  const { createNode, updateNode, moveNode, deleteNode } = useStructureMutations()
  const [renameValue, setRenameValue] = useState('')
  const [permissionsValue, setPermissionsValue] = useState('')
  const [addDialog, setAddDialog] = useState(null)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [duplicateOpen, setDuplicateOpen] = useState(false)
  const [dismissedIssueKeys, setDismissedIssueKeys] = useState(() => new Set())
  const queryClient = useQueryClient()

  const structure = data?.structure
  const structureRules = structure?.rules
  const issues = data?.issues || []
  const nodes = structure?.nodes || []
  const tree = structure?.tree || []
  const organization = structure?.organization
  const nodesById = useMemo(() => buildNodesById(nodes), [nodes])
  const selectedNode = selectedNodeId ? nodesById[selectedNodeId] : null
  const inheritedTags = useMemo(
    () => (selectedNode ? collectInheritedTags(selectedNode, nodesById) : []),
    [selectedNode, nodesById],
  )

  const mutationBusy =
    createNode.isPending ||
    updateNode.isPending ||
    moveNode.isPending ||
    deleteNode.isPending
  const busy = externalBusy || mutationBusy || isLoading

  useEffect(() => {
    if (loadError && setError) setError(loadError.message)
  }, [loadError, setError])

  useEffect(() => {
    if (setBusy) setBusy(mutationBusy || isLoading)
  }, [mutationBusy, isLoading, setBusy])

  useEffect(() => {
    if (selectedNode) {
      setRenameValue(selectedNode.display_name || '')
      setPermissionsValue(formatReadPrincipals(selectedNode.permissions))
    }
  }, [selectedNode])

  useEffect(() => {
    if (!structure || selectedNodeId || !onSelectNode) return
    const root = nodes.find((n) => n.type === 'organization')
    if (root) onSelectNode(root.id)
  }, [structure, selectedNodeId, nodes, onSelectNode])

  useEffect(() => {
    if (selectedNode?.type === 'collection' && selectedNode.project_id && onCollectionSelect) {
      onCollectionSelect(selectedNode.project_id, selectedNode.default_tags || {})
    }
  }, [selectedNode, onCollectionSelect])

  const breadcrumb = selectedNodeId ? findNodePath(nodesById, selectedNodeId).join(' → ') : ''
  useEffect(() => {
    if (onStructurePath) onStructurePath(breadcrumb)
  }, [breadcrumb, onStructurePath])

  const structureReadOnly = !canManageStructure

  const handleAddRequest = (type, parentId) => {
    if (structureReadOnly) return
    const root = nodes.find((n) => n.type === 'organization')
    const resolvedParent = parentId || selectedNode?.id || root?.id
    if (!resolvedParent) {
      if (setError) setError('Select a parent node first.')
      return
    }
    setAddDialog({ type, parentId: resolvedParent })
  }

  const handleAddConfirm = async (fields) => {
    if (!addDialog) return
    if (setError) setError('')
    try {
      const result = await createNode.mutateAsync({
        type: addDialog.type,
        display_name: fields.display_name,
        parent_id: addDialog.parentId,
        ...(fields.project_id ? { project_id: fields.project_id } : {}),
      })
      setAddDialog(null)
      if (result?.node?.id && onSelectNode) onSelectNode(result.node.id)
      if (result?.node?.type === 'collection' && onCollectionSelect) {
        onCollectionSelect(result.node.project_id, result.node.default_tags || {})
      }
    } catch {
      /* toast from mutation */
    }
  }

  const handleRenameCommit = async () => {
    if (structureReadOnly) return
    if (!selectedNode || renameValue.trim() === selectedNode.display_name) return
    if (setError) setError('')
    try {
      await updateNode.mutateAsync({
        nodeId: selectedNode.id,
        body: { display_name: renameValue.trim() },
      })
    } catch {
      setRenameValue(selectedNode.display_name)
    }
  }

  const handlePermissionsCommit = async () => {
    if (!canManageMembers || selectedNode?.type !== 'collection') return
    const nextPermissions = parseReadPrincipals(permissionsValue)
    const currentPermissions = selectedNode.permissions || {}
    const same =
      formatReadPrincipals(nextPermissions) === formatReadPrincipals(currentPermissions)
    if (same) return
    if (setError) setError('')
    try {
      await updateNode.mutateAsync({
        nodeId: selectedNode.id,
        body: { permissions: nextPermissions },
      })
    } catch {
      setPermissionsValue(formatReadPrincipals(selectedNode.permissions))
    }
  }

  const handleMove = async (nodeId, body) => {
    if (structureReadOnly) return
    if (setError) setError('')
    try {
      await moveNode.mutateAsync({ nodeId, body })
    } catch {
      /* toast */
    }
  }

  const handleDeleteConfirm = async ({ cascade, hardProject }) => {
    if (!deleteTarget) return
    if (setError) setError('')
    try {
      await deleteNode.mutateAsync({
        nodeId: deleteTarget.id,
        options: { cascade, hardProject },
      })
      setDeleteTarget(null)
      if (onSelectNode) onSelectNode(null)
    } catch {
      /* toast */
    }
  }

  const collections = nodes.filter((n) => n.type === 'collection')
  const layoutClass = compact
    ? 'flex flex-col gap-3 max-h-[360px] overflow-y-auto'
    : 'grid gap-4 lg:grid-cols-2'

  return (
    <div className={compact ? 'p-2 space-y-3' : 'space-y-4'}>
      {showHeader && (
        <>
          <h2 className="text-lg font-semibold text-slate-900">{COPY.structureTitle}</h2>
          <p className="text-sm text-slate-600">{COPY.structureHint}</p>
        </>
      )}
      {breadcrumb && (
        <p className="text-xs text-indigo-800 bg-indigo-50 border border-indigo-100 rounded-lg px-2 py-1.5">
          {breadcrumb}
        </p>
      )}
      {issues.length > 0 && (
        <ul className="space-y-1">
          {issues
            .filter((issue) => !dismissedIssueKeys.has(`${issue.code}-${issue.message}`))
            .map((issue) => {
              const issueKey = `${issue.code}-${issue.message}`
              return (
                <li
                  key={issueKey}
                  className={`text-xs rounded-lg px-2 py-1.5 flex items-start justify-between gap-2 ${
                    issue.severity === 'block'
                      ? 'bg-red-50 text-red-900 border border-red-200'
                      : 'bg-amber-50 text-amber-900 border border-amber-200'
                  }`}
                >
                  <span>{issue.message}</span>
                  {issue.severity !== 'block' && (
                    <button
                      type="button"
                      className="shrink-0 text-slate-500 hover:text-slate-800"
                      aria-label="Dismiss warning"
                      onClick={() => {
                        setDismissedIssueKeys((prev) => new Set(prev).add(issueKey))
                      }}
                    >
                      ×
                    </button>
                  )}
                </li>
              )
            })}
        </ul>
      )}
      {collections.length === 0 && showHeader && (
        <p className="text-sm text-slate-700 bg-slate-50 border border-slate-200 rounded-lg p-3">
          {COPY.structureEmptyCta}
        </p>
      )}
      <StructureToolbar
        selectedNode={selectedNode || nodes.find((n) => n.type === 'organization')}
        structureRules={structureRules}
        busy={busy}
        readOnly={structureReadOnly}
        onAdd={handleAddRequest}
        onDelete={() => selectedNode && setDeleteTarget(selectedNode)}
      />
      <div className={layoutClass}>
        <StructureTree
          tree={tree}
          nodesById={nodesById}
          selectedId={selectedNodeId}
          onSelect={onSelectNode}
          onMove={handleMove}
          structureRules={structureRules}
          busy={busy}
          readOnly={structureReadOnly}
        />
        <div className="space-y-3">
          <StructureNodePanel
            node={selectedNode}
            organization={organization}
            storageProfileLabel={storageProfileLabel}
            renameValue={renameValue}
            onRenameChange={setRenameValue}
            onRenameCommit={handleRenameCommit}
            permissionsValue={permissionsValue}
            onPermissionsChange={setPermissionsValue}
            onPermissionsCommit={handlePermissionsCommit}
            canEditPermissions={canManageMembers}
            readOnly={structureReadOnly}
            busy={busy}
            inheritedTags={inheritedTags}
          />
          {selectedNode?.type === 'collection' && selectedNode.project_id && !structureReadOnly && (
            <button
              type="button"
              disabled={busy}
              onClick={() => setDuplicateOpen(true)}
              className="w-full px-3 py-2 text-sm border border-slate-300 rounded-lg hover:bg-slate-50 disabled:opacity-50"
            >
              Duplicate library…
            </button>
          )}
        </div>
      </div>
      {addDialog && (
        <AddStructureNodeDialog
          open
          nodeType={addDialog.type}
          onConfirm={handleAddConfirm}
          onClose={() => setAddDialog(null)}
        />
      )}
      <DeleteNodeDialog
        open={Boolean(deleteTarget)}
        node={deleteTarget}
        childCount={
          deleteTarget
            ? nodes.filter((n) => n.parent_id === deleteTarget.id).length
            : 0
        }
        busy={busy}
        onClose={() => setDeleteTarget(null)}
        onConfirm={handleDeleteConfirm}
      />
      <DuplicateLibraryDialog
        open={duplicateOpen}
        sourceProjectId={selectedNode?.project_id}
        sourceDisplayName={selectedNode?.display_name}
        onClose={() => setDuplicateOpen(false)}
        onSuccess={() => {
          queryClient.invalidateQueries({ queryKey: ['workspace', 'structure'] })
          setDuplicateOpen(false)
        }}
      />
    </div>
  )
}

StructureEditorPanel.propTypes = {
  compact: PropTypes.bool,
  showHeader: PropTypes.bool,
  selectedNodeId: PropTypes.string,
  onSelectNode: PropTypes.func,
  onCollectionSelect: PropTypes.func,
  onStructurePath: PropTypes.func,
  storageProfileLabel: PropTypes.string,
  busy: PropTypes.bool,
  setBusy: PropTypes.func,
  setError: PropTypes.func,
}
