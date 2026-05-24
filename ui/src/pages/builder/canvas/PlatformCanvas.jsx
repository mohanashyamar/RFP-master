import PropTypes from 'prop-types'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import {
  Background,
  Controls,
  MiniMap,
  ReactFlow,
  useEdgesState,
  useNodesState,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { toast } from 'sonner'
import { useWorkspaceStructure } from '../../../hooks/useApiQuery'
import { useStructureMutations } from '../../../hooks/useStructureMutations'
import { buildNodesById, collectInheritedTags } from '../../studio/structure-utils'
import { patchOrganization } from '../../../studio/workspace-api'
import {
  compilePlatformDesign,
  getPlatformDesign,
  listBuilderModels,
  listCredentials,
  savePlatformDesign,
  saveCredential,
  testCredential,
} from '../../../studio/builder-api'
import { loadCanvasPositions } from '../../../lib/canvas-persistence'
import { computeHierarchyLayout, mergePositions } from './layout'
import { findReparentTarget, isValidHierarchyConnect } from './canvas-reparent'
import { OrgNode } from './nodes/OrgNode'
import { DivisionNode } from './nodes/DivisionNode'
import { TeamNode } from './nodes/TeamNode'
import { CollectionNode } from './nodes/CollectionNode'
import { HierarchyEdge } from './edges/HierarchyEdge'
import { SetupGuideStrip } from './SetupGuideStrip'
import { AddStructureNodeDialog } from '../AddStructureNodeDialog'
import { DeleteNodeDialog } from '../DeleteNodeDialog'
import { BlockInspector } from '../BlockInspector'
import { StructureNodePanel } from '../../studio/StructureNodePanel'
import { CredentialForm, defaultCredentialForm } from '../../../components/CredentialForm'

const CANVAS_STORAGE_KEY = 'rfp-product:canvas:platform-v2'

const NODE_TYPES = {
  organization: OrgNode,
  division: DivisionNode,
  team: TeamNode,
  collection: CollectionNode,
}

const EDGE_TYPES = {
  hierarchy: HierarchyEdge,
}

// --- Build ReactFlow arrays from workspace tree ---
function buildReactFlowData(flatNodes, tree, callbacks, savedPositions) {
  if (!flatNodes?.length) return { rfNodes: [], rfEdges: [] }

  const computed = computeHierarchyLayout(tree)
  const positions = mergePositions(computed, savedPositions)

  const childCountMap = {}
  flatNodes.forEach((n) => {
    if (n.parent_id) childCountMap[n.parent_id] = (childCountMap[n.parent_id] || 0) + 1
  })

  const rfNodes = flatNodes.map((node) => ({
    id: node.id,
    type: node.type,
    position: positions[node.id] || { x: 400, y: 200 },
    data: {
      id: node.id,
      display_name: node.display_name,
      project_id: node.project_id,
      nodeType: node.type,
      childCount: childCountMap[node.id] || 0,
      status: node.summary?.status ?? 'default',
      callbacks,
    },
    deletable: node.type !== 'organization',
  }))

  const rfEdges = flatNodes
    .filter((n) => n.parent_id)
    .map((n) => ({
      id: `h-${n.parent_id}-${n.id}`,
      source: n.parent_id,
      target: n.id,
      type: 'hierarchy',
      animated: false,
      reconnectable: true,
    }))

  return { rfNodes, rfEdges }
}

// --- Right panel for selected node ---
function NodeDetailPanel({ selectedNodeId, nodesById, organization, mutations, onClose }) {
  const node = nodesById[selectedNodeId]
  const [renameValue, setRenameValue] = useState('')

  useEffect(() => {
    if (node) setRenameValue(node.display_name || '')
  }, [node?.id, node?.display_name])

  const inheritedTags = useMemo(
    () => (node ? collectInheritedTags(node, nodesById) : []),
    [node, nodesById],
  )

  const handleRenameCommit = () => {
    if (!node || renameValue.trim() === node.display_name) return
    mutations.updateNode.mutate({
      nodeId: node.id,
      body: { display_name: renameValue.trim() },
    })
  }

  if (!node) return null

  return (
    <div className="w-80 border-l border-slate-200 bg-white flex flex-col">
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
          busy={mutations.updateNode.isPending}
          inheritedTags={inheritedTags}
        />
        {node.type === 'collection' && node.project_id && (
          <div className="mt-4 space-y-2">
            <a
              href={`#/libraries/${node.project_id}`}
              className="flex items-center gap-2 w-full px-3 py-2 text-sm text-indigo-700 bg-indigo-50 rounded-lg hover:bg-indigo-100 font-medium"
            >
              Open Library ↗
            </a>
            <a
              href={`#/libraries/${node.project_id}/pipeline`}
              className="flex items-center gap-2 w-full px-3 py-2 text-sm text-slate-700 bg-slate-50 rounded-lg hover:bg-slate-100 font-medium"
            >
              Open Pipeline ↗
            </a>
          </div>
        )}
      </div>
    </div>
  )
}

// --- Infrastructure config panel (kept for zero regressions in Phase 1) ---
function InfraAccordion({ design, offlineModels, busy, onBlockChange, onSave, onCompile, credentials, credForm, setCredForm, onSaveCredential, onTestCredential }) {
  const [open, setOpen] = useState(false)
  const [selectedBlock, setSelectedBlock] = useState(null)
  const blocks = design?.blocks || {}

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
        <span>Platform configuration — DB, models, credentials</span>
        <span className="text-slate-400 text-xs">{open ? '▲ hide' : '▼ show'}</span>
      </button>
      {open && (
        <div className="px-4 pb-4 space-y-4">
          {/* Block selector + inspector */}
          <div className="grid gap-4 lg:grid-cols-3">
            <div className="space-y-2">
              <p className="text-xs text-slate-500 font-medium">Infrastructure blocks</p>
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
                disabled={busy}
              />
            </div>
          </div>

          {/* Credentials */}
          <div className="border border-slate-200 rounded-xl p-4 space-y-3">
            <h3 className="text-sm font-semibold text-slate-900">🔑 API credentials</h3>
            <p className="text-xs text-slate-500">Keys are stored server-side; designs reference credentials by ID only.</p>
            <ul className="text-sm text-slate-700 space-y-1">
              {credentials.map((c) => (
                <li key={c.id} className="flex justify-between gap-2 py-0.5">
                  <span>{c.label} ({c.provider})</span>
                  <button
                    type="button"
                    className="text-indigo-600 text-xs hover:underline"
                    onClick={() => onTestCredential(c.id)}
                  >
                    Test
                  </button>
                </li>
              ))}
            </ul>
            <CredentialForm
              credForm={credForm}
              setCredForm={setCredForm}
              disabled={busy}
              onSubmit={onSaveCredential}
            />
          </div>

          {/* Save / compile actions */}
          <div className="flex gap-2 flex-wrap">
            <button
              type="button"
              disabled={busy}
              onClick={() => onSave(false)}
              className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg hover:bg-slate-50 disabled:opacity-50"
            >
              Save design
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={() => onSave(true)}
              className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
            >
              Save & compile
            </button>
            <button
              type="button"
              disabled={busy}
              onClick={onCompile}
              className="px-3 py-1.5 text-sm bg-slate-800 text-white rounded-lg hover:bg-slate-900 disabled:opacity-50"
            >
              Compile
            </button>
          </div>
        </div>
      )}
    </div>
  )
}

// --- Main canvas ---
export function PlatformCanvas() {
  const navigate = useNavigate()

  // Workspace structure (hierarchy)
  const { data: structureData, isLoading: structureLoading, error: structureError } = useWorkspaceStructure()
  const mutations = useStructureMutations()

  // Platform design (infrastructure blocks)
  const [design, setDesign] = useState(null)
  const [offlineModels, setOfflineModels] = useState({ embedding: [], rerank: [] })
  const [credentials, setCredentials] = useState([])
  const [credForm, setCredForm] = useState(defaultCredentialForm())
  const [infraBusy, setInfraBusy] = useState(false)
  const [infraError, setInfraError] = useState('')

  // Canvas state
  const [nodes, setNodes, onNodesChange] = useNodesState([])
  const [edges, setEdges, onEdgesChange] = useEdgesState([])
  const [selectedNodeId, setSelectedNodeId] = useState(null)
  const [addDialog, setAddDialog] = useState(null)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [dropTargetId, setDropTargetId] = useState(null)
  const savedPositionsRef = useRef(null)
  const structureSnapshotRef = useRef('')

  // Load saved canvas positions from localStorage once
  useEffect(() => {
    savedPositionsRef.current = loadCanvasPositions(CANVAS_STORAGE_KEY) || {}
  }, [])

  // Load infrastructure design
  useEffect(() => {
    Promise.all([
      getPlatformDesign(),
      listBuilderModels('embedding'),
      listBuilderModels('rerank'),
      listCredentials(),
    ])
      .then(([d, emb, rnk, creds]) => {
        setDesign(d.design)
        setOfflineModels({ embedding: emb.models || [], rerank: rnk.models || [] })
        setCredentials(creds.credentials || [])
      })
      .catch((e) => setInfraError(e.message))
  }, [])

  // Callbacks (stable reference via useMemo)
  const callbacks = useMemo(
    () => ({
      onRenameOrg: async (newName) => {
        try {
          await patchOrganization({ display_name: newName })
          mutations.invalidate()
        } catch (e) {
          toast.error(e.message)
        }
      },
      onRenameNode: (nodeId, newName) => {
        mutations.updateNode.mutate({ nodeId, body: { display_name: newName } })
      },
      onAddChild: (parentId, childType) => setAddDialog({ parentId, childType }),
      onDelete: (nodeId) => {
        const n = nodesById[nodeId]
        if (n && n.type !== 'organization') setDeleteTarget(n)
      },
      onOpenLibrary: (projectId) => navigate(`/libraries/${projectId}`),
      onReparent: (childId, parentId) => {
        if (!childId || !parentId) return
        mutations.moveNode.mutateAsync({
          nodeId: childId,
          body: { parent_id: parentId, sort_order: 0 },
        })
      },
    }),
    // eslint-disable-next-line react-hooks/exhaustive-deps
    [navigate],
  )

  // Derive nodesById from structure
  const structure = structureData?.structure
  const flatNodes = structure?.nodes || []
  const tree = structure?.tree || []
  const organization = structure?.organization
  const structureRules = structure?.rules

  const nodesById = useMemo(() => buildNodesById(flatNodes), [flatNodes])

  // Sync structure → ReactFlow nodes/edges
  useEffect(() => {
    if (!structure) return
    const snap = JSON.stringify(flatNodes.map((n) => n.id + n.display_name))
    if (snap === structureSnapshotRef.current) return
    structureSnapshotRef.current = snap

    const { rfNodes, rfEdges } = buildReactFlowData(
      flatNodes,
      tree,
      callbacks,
      savedPositionsRef.current,
    )
    setNodes(rfNodes)
    setEdges(rfEdges)
  }, [structure, flatNodes, tree, callbacks, setNodes, setEdges])

  // Update callbacks in node data when callbacks change without re-running full layout
  useEffect(() => {
    setNodes((nds) =>
      nds.map((n) => ({
        ...n,
        data: { ...n.data, callbacks },
      })),
    )
  }, [callbacks, setNodes])

  useEffect(() => {
    setNodes((nds) =>
      nds.map((n) => ({
        ...n,
        data: { ...n.data, isDropTarget: n.id === dropTargetId },
      })),
    )
  }, [dropTargetId, setNodes])

  const persistNodePosition = useCallback((node) => {
    savedPositionsRef.current = {
      ...(savedPositionsRef.current || {}),
      [node.id]: node.position,
    }
    try {
      localStorage.setItem(CANVAS_STORAGE_KEY, JSON.stringify(savedPositionsRef.current))
    } catch {
      /* quota or private mode */
    }
  }, [])

  const handleStructureReparent = useCallback(
    async (childId, parentId) => {
      if (!childId || !parentId) return
      try {
        await mutations.moveNode.mutateAsync({
          nodeId: childId,
          body: { parent_id: parentId, sort_order: 0 },
        })
      } catch {
        /* toast from mutation */
      }
    },
    [mutations],
  )

  const onConnect = useCallback(
    (connection) => {
      const { source, target } = connection
      if (!isValidHierarchyConnect({ sourceId: source, targetId: target, nodesById, structureRules })) {
        toast.error('Invalid hierarchy connection for this node type.')
        return
      }
      handleStructureReparent(target, source)
    },
    [nodesById, structureRules, handleStructureReparent],
  )

  const onReconnect = useCallback(
    (oldEdge, newConnection) => {
      const source = newConnection.source
      const target = newConnection.target
      if (!source || !target) return
      if (!isValidHierarchyConnect({ sourceId: source, targetId: target, nodesById, structureRules })) {
        toast.error('Invalid hierarchy connection for this node type.')
        return
      }
      handleStructureReparent(target, source)
    },
    [nodesById, structureRules, handleStructureReparent],
  )

  const onNodeDrag = useCallback(
    (evt, node) => {
      if (node.type === 'organization' || evt.altKey) {
        setDropTargetId(null)
        return
      }
      const targetId = findReparentTarget({
        draggedNode: node,
        rfNodes: nodes,
        nodesById,
        structureRules,
      })
      setDropTargetId(targetId)
    },
    [nodes, nodesById, structureRules],
  )

  const onNodeDragStop = useCallback(
    (evt, node) => {
      setDropTargetId(null)
      if (node.type === 'organization') {
        persistNodePosition(node)
        return
      }
      if (evt.altKey) {
        persistNodePosition(node)
        return
      }
      const newParentId = findReparentTarget({
        draggedNode: node,
        rfNodes: nodes,
        nodesById,
        structureRules,
      })
      if (newParentId && newParentId !== nodesById[node.id]?.parent_id) {
        handleStructureReparent(node.id, newParentId)
      }
      persistNodePosition(node)
    },
    [nodes, nodesById, structureRules, persistNodePosition, handleStructureReparent],
  )

  // Delete key on selected node
  useEffect(() => {
    const handler = (e) => {
      if ((e.key === 'Delete' || e.key === 'Backspace') && selectedNodeId) {
        const n = nodesById[selectedNodeId]
        if (n && n.type !== 'organization') setDeleteTarget(n)
      }
    }
    globalThis.addEventListener('keydown', handler)
    return () => globalThis.removeEventListener('keydown', handler)
  }, [selectedNodeId, nodesById])

  // Create node handler
  const handleAddConfirm = async (fields) => {
    if (!addDialog) return
    try {
      const result = await mutations.createNode.mutateAsync({
        type: addDialog.childType,
        display_name: fields.display_name,
        parent_id: addDialog.parentId,
        ...(fields.project_id ? { project_id: fields.project_id } : {}),
      })
      setAddDialog(null)
      if (result?.node?.id) setSelectedNodeId(result.node.id)
    } catch {
      /* toast from mutation */
    }
  }

  // Delete node handler
  const handleDeleteConfirm = async ({ cascade, hardProject }) => {
    if (!deleteTarget) return
    try {
      await mutations.deleteNode.mutateAsync({
        nodeId: deleteTarget.id,
        options: { cascade, hardProject },
      })
      setDeleteTarget(null)
      setSelectedNodeId(null)
    } catch {
      /* toast */
    }
  }

  // Infrastructure save/compile
  const handleInfraSave = async (compile = false) => {
    setInfraBusy(true)
    setInfraError('')
    try {
      await savePlatformDesign(design, compile)
      toast.success(compile ? 'Saved and compiled.' : 'Platform design saved.')
    } catch (e) {
      setInfraError(e.message)
    } finally {
      setInfraBusy(false)
    }
  }

  const handleInfraCompile = async () => {
    setInfraBusy(true)
    setInfraError('')
    try {
      const res = await compilePlatformDesign()
      toast.success(`Compiled ${(res.libraries_compiled || []).length} libraries.`)
    } catch (e) {
      setInfraError(e.message)
    } finally {
      setInfraBusy(false)
    }
  }

  const handleSaveCredential = async () => {
    setInfraBusy(true)
    try {
      await saveCredential(credForm)
      setCredForm(defaultCredentialForm())
      const creds = await listCredentials()
      setCredentials(creds.credentials || [])
      toast.success('Credential saved.')
    } catch (e) {
      setInfraError(e.message)
    } finally {
      setInfraBusy(false)
    }
  }

  const handleTestCredential = async (credId) => {
    try {
      const r = await testCredential(credId)
      if (r.ok) toast.success(`Connection OK (${r.model_count} models)`)
      else toast.error(`Test failed: ${r.error}`)
    } catch (e) {
      toast.error(e.message)
    }
  }

  // Setup guide state
  const dbConfigured = Boolean(design?.blocks?.vector_store?.provider)
  const hasCollections = flatNodes.some((n) => n.type === 'collection')
  const modelsConfigured = Boolean(design?.blocks?.embedding_default?.model_id)
  const orgGuideState = (() => {
    if (hasCollections) return 'done'
    if (flatNodes.some((n) => n.type !== 'organization')) return 'warn'
    return 'todo'
  })()
  const guideStates = {
    dbState: dbConfigured ? 'done' : 'todo',
    orgState: orgGuideState,
    modelsState: modelsConfigured ? 'done' : 'todo',
    connectState: 'todo',
  }

  const mutationBusy = mutations.createNode.isPending || mutations.deleteNode.isPending

  const onNodeClick = useCallback((_evt, node) => setSelectedNodeId(node.id), [])
  const onPaneClick = useCallback(() => setSelectedNodeId(null), [])

  // Minimap node color
  const minimapNodeColor = useCallback((n) => {
    const colors = {
      organization: '#475569',
      division: '#6366f1',
      team: '#818cf8',
      collection: '#3b82f6',
    }
    return colors[n.type] || '#94a3b8'
  }, [])

  if (structureLoading) {
    return (
      <div className="flex items-center justify-center h-64 text-slate-400 text-sm">
        Loading workspace structure…
      </div>
    )
  }

  return (
    <div className="flex flex-col">
      <SetupGuideStrip {...guideStates} />

      {(structureError || infraError) && (
        <div className="px-4 py-2 bg-red-50 border-b border-red-200 text-sm text-red-700">
          {structureError?.message || infraError}
        </div>
      )}

      {/* canvas row — explicit viewport height minus header (~4.25rem) + main padding-top (2rem) + strip (2.5rem) + buffer */}
      <div className="flex overflow-hidden" style={{ height: 'calc(100vh - 9rem)' }}>
        {/* Canvas */}
        <div className="flex-1 bg-slate-50">
          {/* Custom SVG marker for hierarchy arrows */}
          <svg style={{ position: 'absolute', width: 0, height: 0 }}>
            <defs>
              <marker id="hierarchy-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">
                <path d="M0,0 L0,6 L6,3 z" fill="#94a3b8" />
              </marker>
            </defs>
          </svg>

          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            nodeTypes={NODE_TYPES}
            edgeTypes={EDGE_TYPES}
            onNodeClick={onNodeClick}
            onPaneClick={onPaneClick}
            onConnect={onConnect}
            onReconnect={onReconnect}
            onNodeDrag={onNodeDrag}
            onNodeDragStop={onNodeDragStop}
            nodesConnectable
            edgesReconnectable
            fitView
            fitViewOptions={{ padding: 0.15 }}
            minZoom={0.2}
            maxZoom={2}
            nodeDragThreshold={5}
            deleteKeyCode={null}
          >
            <Background gap={20} color="#e2e8f0" />
            <Controls />
            <MiniMap nodeColor={minimapNodeColor} zoomable pannable />
          </ReactFlow>
        </div>

        {/* Right panel: selected node details */}
        {selectedNodeId && (
          <NodeDetailPanel
            selectedNodeId={selectedNodeId}
            nodesById={nodesById}
            organization={organization}
            mutations={mutations}
            onClose={() => setSelectedNodeId(null)}
          />
        )}
      </div>

      {/* Infrastructure config — collapsible, zero-regression access for Phase 1 */}
      <InfraAccordion
        design={design}
        offlineModels={offlineModels}
        busy={infraBusy || mutationBusy}
        onBlockChange={(blockId, blockData) =>
          setDesign((prev) => ({ ...prev, blocks: { ...(prev?.blocks || {}), [blockId]: blockData } }))
        }
        onSave={handleInfraSave}
        onCompile={handleInfraCompile}
        credentials={credentials}
        credForm={credForm}
        setCredForm={setCredForm}
        onSaveCredential={handleSaveCredential}
        onTestCredential={handleTestCredential}
      />

      {/* Dialogs */}
      <AddStructureNodeDialog
        open={Boolean(addDialog)}
        nodeType={addDialog?.childType}
        onConfirm={handleAddConfirm}
        onClose={() => setAddDialog(null)}
      />
      <DeleteNodeDialog
        open={Boolean(deleteTarget)}
        node={deleteTarget}
        busy={mutationBusy}
        onClose={() => setDeleteTarget(null)}
        onConfirm={handleDeleteConfirm}
      />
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
})

const structureMutationsPropType = PropTypes.shape({
  updateNode: mutationPropType,
  createNode: mutationPropType,
  deleteNode: mutationPropType,
  moveNode: mutationPropType,
})

NodeDetailPanel.propTypes = {
  selectedNodeId: PropTypes.string,
  nodesById: PropTypes.objectOf(structureNodePropType).isRequired,
  organization: PropTypes.object,
  mutations: structureMutationsPropType.isRequired,
  onClose: PropTypes.func.isRequired,
}

const credentialPropType = PropTypes.shape({
  id: PropTypes.string,
  label: PropTypes.string,
  provider: PropTypes.string,
})

InfraAccordion.propTypes = {
  design: PropTypes.object,
  offlineModels: PropTypes.object,
  busy: PropTypes.bool,
  onBlockChange: PropTypes.func,
  onSave: PropTypes.func,
  onCompile: PropTypes.func,
  credentials: PropTypes.arrayOf(credentialPropType),
  credForm: PropTypes.object,
  setCredForm: PropTypes.func,
  onSaveCredential: PropTypes.func,
  onTestCredential: PropTypes.func,
}
