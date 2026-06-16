import PropTypes from 'prop-types'
import { useEffect, useMemo, useState } from 'react'
import { useSafeNavigate } from '../../../hooks/useSafeNavigate'
import { useTenantRoutes } from '../../../hooks/useTenantRoutes'
import { sanitizeInternalPath } from '../../../lib/safe-internal-path'
import { OrgCloudInferencePanel } from '../../../components/models/OrgCloudInferencePanel'
import { isModelReadyForUse } from '../../../studio/model-catalog-api'
import { collectInheritedTags } from '../../studio/structure-utils'
import {
  formatReadPrincipals,
  parseReadPrincipals,
  StructureNodePanel,
} from '../../studio/StructureNodePanel'
import { BlockInspector } from '../BlockInspector'
import { CredentialForm } from '../../../components/CredentialForm'

export function NodeDetailPanel({
  selectedNodeId,
  nodesById,
  organization,
  mutations,
  readOnly = false,
  canEditPermissions = false,
  onClose,
  onDeleteNode,
  embedded = false,
}) {
  const routes = useTenantRoutes()
  const navigate = useSafeNavigate(routes.libraries)
  const node = nodesById[selectedNodeId]
  const [renameValue, setRenameValue] = useState('')
  const [permissionsValue, setPermissionsValue] = useState('')
  useEffect(() => {
    if (node) {
      setRenameValue(node.display_name || '')
      setPermissionsValue(formatReadPrincipals(node.permissions))
    }
  }, [node?.id, node?.display_name, node?.permissions])
  const inheritedTags = useMemo(
    () => (node ? collectInheritedTags(node, nodesById) : []),
    [node, nodesById],
  )
  const handleRenameCommit = () => {
    if (readOnly) return
    if (!node || renameValue.trim() === node.display_name) return
    mutations.updateNode.mutate({
      nodeId: node.id,
      body: { display_name: renameValue.trim() },
    })
  }
  const handlePermissionsCommit = () => {
    if (!canEditPermissions || readOnly || node?.type !== 'collection') return
    const nextPermissions = parseReadPrincipals(permissionsValue)
    const same =
      formatReadPrincipals(nextPermissions) === formatReadPrincipals(node.permissions)
    if (same) return
    mutations.updateNode.mutate({
      nodeId: node.id,
      body: { permissions: nextPermissions },
    })
  }
  if (!node) return null
  return (
    <aside className="w-72 shrink-0 h-full min-h-0 border-l border-slate-200 bg-white flex flex-col" aria-label="Node details sidebar">
      <div className="flex items-center justify-between px-4 py-3 border-b border-slate-100">
        <span className="text-sm font-semibold text-slate-700">Node details</span>
        <button
          type="button"
          onClick={onClose}
          className="text-slate-400 hover:text-slate-600 text-lg leading-none"
        >
          ×
        </button>
      </div>
      <div className="flex-1 overflow-y-auto p-4">
        <StructureNodePanel
          node={node}
          organization={organization}
          renameValue={renameValue}
          onRenameChange={setRenameValue}
          onRenameCommit={handleRenameCommit}
          permissionsValue={permissionsValue}
          onPermissionsChange={setPermissionsValue}
          onPermissionsCommit={handlePermissionsCommit}
          canEditPermissions={canEditPermissions}
          readOnly={readOnly}
          busy={mutations.updateNode.isPending}
          inheritedTags={inheritedTags}
        />
        {node.type === 'collection' && node.project_id && (
          <div className="mt-4 space-y-2">
            <button
              type="button"
              className="flex items-center gap-2 w-full px-3 py-2 text-sm text-indigo-700 bg-indigo-50 rounded-lg hover:bg-indigo-100 font-medium"
              onClick={() =>
                navigate(sanitizeInternalPath(routes.libraryDocuments(node.project_id), routes.libraries))
              }
            >
              Open documents ↗
            </button>
            <button
              type="button"
              className="flex items-center gap-2 w-full px-3 py-2 text-sm text-violet-700 bg-violet-50 rounded-lg hover:bg-violet-100 font-medium"
              onClick={() =>
                navigate(sanitizeInternalPath(routes.libraryDesign(node.project_id), routes.libraries))
              }
            >
              Edit pipeline on canvas ↗
            </button>
          </div>
        )}
        {node.type !== 'organization' && onDeleteNode && !readOnly && (
          <button
            type="button"
            disabled={mutations.deleteNode.isPending}
            onClick={() => onDeleteNode(node)}
            className="mt-4 w-full px-3 py-2 text-sm text-red-700 border border-red-200 rounded-lg hover:bg-red-50 disabled:opacity-50"
          >
            Delete node…
          </button>
        )}
      </div>
    </aside>
  )
}

const modelsReadyForSave = (offlineModels, blocks) => {
  const embedList = offlineModels?.embedding || []
  const rerankList = offlineModels?.rerank || []
  if (!embedList.length || !rerankList.length) return false
  const embedId = blocks?.embedding_default?.model_id || ''
  const rerankId = blocks?.rerank_default?.model_id || ''
  if (!embedId || !rerankId) return false
  const embed = embedList.find((m) => m.id === embedId)
  const rerank = rerankList.find((m) => m.id === rerankId)
  if (!embed || !rerank) return false
  return isModelReadyForUse(embed) && isModelReadyForUse(rerank)
}

export function InfraAccordion({
  design,
  offlineModels,
  busy,
  readOnly = false,
  defaultOpen = false,
  orgId,
  onBlockChange,
  onSave,
  onReset,
  credentials,
  credForm,
  setCredForm,
  onSaveCredential,
  onTestCredential,
  onDeleteCredential,
  onModelsChanged,
}) {
  const [open, setOpen] = useState(defaultOpen)
  const [selectedBlock, setSelectedBlock] = useState(null)
  const blocks = design?.blocks || {}
  const modelsReady = modelsReadyForSave(offlineModels, blocks)
  const INFRA_BLOCKS = [
    { id: 'vector_store', label: '🗄 Vector DB' },
    { id: 'embedding_default', label: '🧮 Embedding' },
    { id: 'rerank_default', label: '🔀 Reranker' },
  ]
  return (
    <div className="border-t border-slate-200 bg-white">
      <button
        type="button"
        className="w-full flex items-center justify-between px-4 py-3 text-sm font-semibold text-slate-700 hover:bg-slate-50"
        onClick={() => setOpen((v) => !v)}
      >
        <span>Organization defaults — storage, models, credentials</span>
        <span className="text-slate-400 text-xs">{open ? '▲ hide' : '▼ show'}</span>
      </button>
      {open && (
        <div className="px-4 pb-4 space-y-4">
          {readOnly && (
            <p className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2">
              Organization defaults are read-only for your role. Contact an org admin to change storage, models, or credentials.
            </p>
          )}
          {!readOnly && !modelsReady && (
            <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2" role="alert">
              No embedding and reranker models are ready yet. Ask your vendor to register models in the catalog,
              download weights to the model server, and activate them before saving organization defaults.
            </p>
          )}
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="space-y-2">
              <p className="text-xs text-slate-500 font-medium">Defaults (fixed platform capabilities)</p>
              <div className="flex flex-col gap-1.5">
                {INFRA_BLOCKS.map((b) => (
                  <button
                    key={b.id}
                    type="button"
                    onClick={() => setSelectedBlock(b.id === selectedBlock ? null : b.id)}
                    className={`px-3 py-2 text-sm rounded-lg border text-left transition-colors ${
                      selectedBlock === b.id
                        ? 'border-indigo-400 bg-indigo-50 text-indigo-800'
                        : 'border-slate-200 hover:bg-slate-50 text-slate-700'
                    }`}
                  >
                    {b.label}
                  </button>
                ))}
              </div>
            </div>
            <div className="lg:col-span-2 border border-slate-200 rounded-xl bg-white min-h-[100px]">
              <BlockInspector
                blockId={selectedBlock}
                blockData={selectedBlock ? blocks[selectedBlock] : null}
                onChange={(data) => onBlockChange(selectedBlock, data)}
                offlineModels={offlineModels}
                disabled={busy || readOnly}
              />
            </div>
          </div>
          <OrgCloudInferencePanel
            orgId={orgId}
            readOnly={readOnly}
            busy={busy}
            onChanged={onModelsChanged}
          />
          <div className="border border-slate-200 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-semibold text-slate-900">🔑 API credentials</h3>
            <p className="text-xs text-slate-500">Keys are stored server-side; designs reference credentials by ID only.</p>
            <ul className="text-sm text-slate-700 space-y-1">
              {credentials.map((c) => (
                <li key={c.id} className="flex justify-between items-center gap-2 py-0.5">
                  <span>{c.label} ({c.provider})</span>
                  <span className="flex items-center gap-2">
                    <button type="button" disabled={readOnly} className="text-indigo-600 text-xs hover:underline disabled:opacity-50" onClick={() => onTestCredential(c.id)}>
                      Test
                    </button>
                    <button type="button" disabled={readOnly} className="text-red-600 text-xs hover:underline disabled:opacity-50" onClick={() => onDeleteCredential(c.id)}>
                      Delete
                    </button>
                  </span>
                </li>
              ))}
            </ul>
            <CredentialForm
              credForm={credForm}
              setCredForm={setCredForm}
              disabled={busy || readOnly}
              onSubmit={onSaveCredential}
            />
          </div>
          <div className="flex gap-2 flex-wrap">
            <button
              type="button"
              disabled={busy || readOnly || !modelsReady}
              onClick={() => onSave()}
              className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
              title={
                modelsReady
                  ? undefined
                  : 'Select active embedding and reranker models and connect cloud API keys if required'
              }
            >
              Save
            </button>
            <button type="button" disabled={busy || readOnly} onClick={onReset} className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg hover:bg-slate-50 disabled:opacity-50">
              Reset to default
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

const mutationPropType = PropTypes.shape({
  mutate: PropTypes.func,
  mutateAsync: PropTypes.func,
  isPending: PropTypes.bool,
})

const structureNodePropType = PropTypes.shape({
  id: PropTypes.string,
  display_name: PropTypes.string,
  type: PropTypes.string,
  project_id: PropTypes.string,
  parent_id: PropTypes.string,
  permissions: PropTypes.object,
})

const structureMutationsPropType = PropTypes.shape({
  updateNode: mutationPropType,
  createNode: mutationPropType,
  deleteNode: mutationPropType,
  moveNode: mutationPropType,
})

const credentialPropType = PropTypes.shape({
  id: PropTypes.string,
  label: PropTypes.string,
  provider: PropTypes.string,
})

NodeDetailPanel.propTypes = {
  selectedNodeId: PropTypes.string,
  nodesById: PropTypes.objectOf(structureNodePropType).isRequired,
  organization: PropTypes.object,
  mutations: structureMutationsPropType.isRequired,
  readOnly: PropTypes.bool,
  canEditPermissions: PropTypes.bool,
  onClose: PropTypes.func.isRequired,
  onDeleteNode: PropTypes.func,
  embedded: PropTypes.bool,
}

InfraAccordion.propTypes = {
  design: PropTypes.shape({
    blocks: PropTypes.object,
  }),
  offlineModels: PropTypes.object,
  busy: PropTypes.bool,
  readOnly: PropTypes.bool,
  defaultOpen: PropTypes.bool,
  orgId: PropTypes.string,
  onBlockChange: PropTypes.func,
  onSave: PropTypes.func,
  onReset: PropTypes.func,
  credentials: PropTypes.arrayOf(credentialPropType),
  credForm: PropTypes.object,
  setCredForm: PropTypes.func,
  onSaveCredential: PropTypes.func,
  onTestCredential: PropTypes.func,
  onDeleteCredential: PropTypes.func,
  onModelsChanged: PropTypes.func,
}
