import PropTypes from 'prop-types'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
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
import { useOrg } from '../../../context/OrgContext'
import { useWorkspaceStructure } from '../../../hooks/useApiQuery'
import { useStructureMutations } from '../../../hooks/useStructureMutations'
import { buildNodesById } from '../../studio/structure-utils'
import { patchOrganization } from '../../../studio/workspace-api'
import {
  getPlatformDesign,
  listBuilderModels,
  listCredentials,
  resetPlatformDesign,
  savePlatformDesign,
  saveCredential,
  testCredential,
  deleteCredential,
} from '../../../studio/builder-api'
import { getCanvasStorageKey, loadCanvasPositions, saveCanvasPositions } from '../../../lib/canvas-persistence'
import { buildReactFlowData } from './platformCanvasLayout'
import { InfraAccordion, NodeDetailPanel } from './PlatformSidePanels'
import { findReparentTarget, isValidHierarchyConnect } from './canvas-reparent'
import { OrgNode } from './nodes/OrgNode'
import { DivisionNode } from './nodes/DivisionNode'
import { TeamNode } from './nodes/TeamNode'
import { CollectionNode } from './nodes/CollectionNode'
import { HierarchyEdge } from './edges/HierarchyEdge'
import { PostSaveHintBanner } from '../../../components/PostSaveHintBanner'
import { SetupGuideStrip } from './SetupGuideStrip'
import { AddStructureNodeDialog } from '../AddStructureNodeDialog'
import { DeleteNodeDialog } from '../DeleteNodeDialog'
import { defaultCredentialForm } from '../../../components/CredentialForm'

const LEGACY_CANVAS_KEY = 'rfp-product:canvas:platform-v2'
const CANVAS_STORAGE_KEY = getCanvasStorageKey('platform', 2)

const NODE_TYPES = {
  organization: OrgNode,
  division: DivisionNode,
  team: TeamNode,
  collection: CollectionNode,
}

const EDGE_TYPES = {
  hierarchy: HierarchyEdge,
}

// --- Main canvas ---
export function PlatformCanvas({ view = 'structure' }) {
  const showStructure = view === 'structure'
  const showInfrastructure = view === 'infrastructure'
  const navigate = useNavigate()
  const [searchParams] = useSearchParams()
  const { organizations, activeOrgId, setActiveOrgId } = useOrg()
  const urlOrg = searchParams.get('org')
  const canvasOrgId = urlOrg || activeOrgId

  useEffect(() => {
    if (urlOrg && urlOrg !== activeOrgId) {
      setActiveOrgId(urlOrg).catch(() => {})
    }
  }, [urlOrg, activeOrgId, setActiveOrgId])

  // Workspace structure (hierarchy)
  const { data: structureData, isLoading: structureLoading, error: structureError } =
    useWorkspaceStructure(canvasOrgId)
  const mutations = useStructureMutations()

  // Platform design (infrastructure blocks)
  const [design, setDesign] = useState(null)
  const [offlineModels, setOfflineModels] = useState({ embedding: [], rerank: [] })
  const [credentials, setCredentials] = useState([])
  const [credForm, setCredForm] = useState(defaultCredentialForm())
  const [infraBusy, setInfraBusy] = useState(false)
  const [infraError, setInfraError] = useState('')
  const [infraPostSaveHint, setInfraPostSaveHint] = useState('')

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
    let saved = loadCanvasPositions(CANVAS_STORAGE_KEY)
    if (!saved) {
      saved = loadCanvasPositions(LEGACY_CANVAS_KEY)
      if (saved) {
        saveCanvasPositions(CANVAS_STORAGE_KEY, Object.entries(saved).map(([id, position]) => ({ id, position })))
      }
    }
    savedPositionsRef.current = saved || {}
  }, [])

  // Load infrastructure design
  useEffect(() => {
    if (!canvasOrgId) return
    Promise.all([
      getPlatformDesign(canvasOrgId),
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
  }, [canvasOrgId])

  // Derive nodesById from structure (must be before canvas callbacks)
  const structure = structureData?.structure
  const flatNodes = structure?.nodes ?? []
  const tree = structure?.tree ?? []
  const organization = structure?.organization
  const structureRules = structure?.rules
  const structureLayoutKey =
    flatNodes.length === 0
      ? ''
      : `${JSON.stringify(tree)}::${flatNodes
          .map((n) => `${n.id}|${n.display_name}|${n.parent_id ?? ''}|${n.type}`)
          .join(';')}`
  const nodesById = useMemo(() => buildNodesById(flatNodes), [structureLayoutKey])

  const mutationsRef = useRef(mutations)
  mutationsRef.current = mutations
  const nodesByIdRef = useRef(nodesById)
  nodesByIdRef.current = nodesById
  const callbacksRef = useRef({})
  callbacksRef.current = {
    onRenameOrg: async (newName) => {
      try {
        await patchOrganization({ display_name: newName })
        mutationsRef.current.invalidate()
      } catch (e) {
        toast.error(e.message)
      }
    },
    onRenameNode: (nodeId, newName) => {
      mutationsRef.current.updateNode.mutate({ nodeId, body: { display_name: newName } })
    },
    onAddChild: (parentId, childType) => setAddDialog({ parentId, childType }),
    onDelete: (nodeId) => {
      const n = nodesByIdRef.current[nodeId]
      if (n && n.type !== 'organization') setDeleteTarget(n)
    },
    onOpenLibrary: (projectId) =>
      navigate(`/app/libraries/${encodeURIComponent(projectId)}/documents`),
    onReparent: (childId, parentId) => {
      if (!childId || !parentId) return
      mutationsRef.current.moveNode.mutateAsync({
        nodeId: childId,
        body: { parent_id: parentId, sort_order: 0 },
      })
    },
  }
  const nodeCallbacks = useMemo(
    () => ({
      onRenameOrg: (name) => callbacksRef.current.onRenameOrg(name),
      onRenameNode: (id, name) => callbacksRef.current.onRenameNode(id, name),
      onAddChild: (parentId, childType) => callbacksRef.current.onAddChild(parentId, childType),
      onDelete: (id) => callbacksRef.current.onDelete(id),
      onOpenLibrary: (id) => callbacksRef.current.onOpenLibrary(id),
      onReparent: (childId, parentId) => callbacksRef.current.onReparent(childId, parentId),
    }),
    [],
  )

  // Sync structure → ReactFlow nodes/edges (keyed by layout, not array reference)
  useEffect(() => {
    if (!structure) return
    if (structureLayoutKey === structureSnapshotRef.current) return
    structureSnapshotRef.current = structureLayoutKey

    const { rfNodes, rfEdges } = buildReactFlowData(
      flatNodes,
      tree,
      nodeCallbacks,
      savedPositionsRef.current,
    )
    setNodes(rfNodes)
    setEdges(rfEdges)
  }, [structure, structureLayoutKey, flatNodes, tree, nodeCallbacks, setNodes, setEdges])

  useEffect(() => {
    setNodes((nds) => {
      let changed = false
      const next = nds.map((n) => {
        const isDropTarget = n.id === dropTargetId
        if (n.data?.isDropTarget === isDropTarget) return n
        changed = true
        return { ...n, data: { ...n.data, isDropTarget } }
      })
      return changed ? next : nds
    })
  }, [dropTargetId, setNodes])

  const persistNodePosition = useCallback((node) => {
    savedPositionsRef.current = {
      ...(savedPositionsRef.current || {}),
      [node.id]: node.position,
    }
    saveCanvasPositions(
      CANVAS_STORAGE_KEY,
      Object.entries(savedPositionsRef.current).map(([id, position]) => ({ id, position })),
    )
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
    (_oldEdge, newConnection) => {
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

  const mutationBusy = mutations.createNode.isPending || mutations.deleteNode.isPending

  // Delete key on selected node
  useEffect(() => {
    const handler = (e) => {
      if ((e.key === 'Delete' || e.key === 'Backspace') && selectedNodeId && !mutationBusy) {
        const n = nodesById[selectedNodeId]
        if (n && n.type !== 'organization') setDeleteTarget(n)
      }
    }
    globalThis.addEventListener('keydown', handler)
    return () => globalThis.removeEventListener('keydown', handler)
  }, [selectedNodeId, nodesById, mutationBusy])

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

  const handleInfraSave = async () => {
    setInfraBusy(true)
    setInfraError('')
    try {
      const res = await savePlatformDesign(design, true, canvasOrgId)
      setInfraPostSaveHint(res.post_save_hint || 'ready')
      toast.success('Organization defaults saved.')
    } catch (e) {
      setInfraError(e.message)
    } finally {
      setInfraBusy(false)
    }
  }

  const handleInfraReset = async () => {
    if (!globalThis.confirm('Reset organization defaults to product defaults?')) return
    setInfraBusy(true)
    setInfraError('')
    try {
      const res = await resetPlatformDesign(canvasOrgId)
      const plat = await getPlatformDesign(canvasOrgId)
      setDesign(plat.design)
      setInfraPostSaveHint(res.post_save_hint || 'ready')
      toast.success('Reset to defaults.')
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

  const handleDeleteCredential = async (credId) => {
    if (!globalThis.confirm('Delete this credential? Designs referencing it will need a new key.')) return
    setInfraBusy(true)
    setInfraError('')
    try {
      await deleteCredential(credId)
      const creds = await listCredentials()
      setCredentials(creds.credentials || [])
      toast.success('Credential deleted.')
    } catch (e) {
      setInfraError(e.message)
      toast.error(e.message)
    } finally {
      setInfraBusy(false)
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
  const connectState = (() => {
    if ((credentials?.length ?? 0) > 0) return 'done'
    if (modelsConfigured && hasCollections) return 'warn'
    return 'todo'
  })()
  const guideStates = {
    dbState: dbConfigured ? 'done' : 'todo',
    orgState: orgGuideState,
    modelsState: modelsConfigured ? 'done' : 'todo',
    connectState,
  }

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
      {organizations.length > 0 && (
        <div className="px-4 py-2 border-b border-slate-200 bg-white flex items-center gap-2">
          <label htmlFor="platform-org-select" className="text-xs text-slate-500 font-medium">
            Organization
          </label>
          <select
            id="platform-org-select"
            value={canvasOrgId}
            onChange={(e) => setActiveOrgId(e.target.value)}
            className="text-sm border border-slate-200 rounded-md px-2 py-1"
          >
            {organizations.map((org) => (
              <option key={org.id} value={org.id}>
                {org.display_name}
              </option>
            ))}
          </select>
        </div>
      )}

      {(structureError || infraError) && (
        <div className="px-4 py-2 bg-red-50 border-b border-red-200 text-sm text-red-700">
          {structureError?.message || infraError}
        </div>
      )}

      {showStructure && (
      <div className="flex overflow-hidden" style={{ height: 'calc(100vh - 9rem)' }}>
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
      )}

      {showInfrastructure && (
      <>
      {infraError && (
        <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3">{infraError}</p>
      )}
      <PostSaveHintBanner hint={infraPostSaveHint} active={null} />
      <InfraAccordion
        design={design}
        offlineModels={offlineModels}
        busy={infraBusy || mutationBusy}
        defaultOpen
        onBlockChange={(blockId, blockData) =>
          setDesign((prev) => ({ ...prev, blocks: { ...(prev?.blocks || {}), [blockId]: blockData } }))
        }
        onSave={handleInfraSave}
        onReset={handleInfraReset}
        credentials={credentials}
        credForm={credForm}
        setCredForm={setCredForm}
        onSaveCredential={handleSaveCredential}
        onTestCredential={handleTestCredential}
        onDeleteCredential={handleDeleteCredential}
      />
      </>
      )}

      {/* Dialogs */}
      {addDialog && (
        <AddStructureNodeDialog
          open
          nodeType={addDialog.childType}
          onConfirm={handleAddConfirm}
          onClose={() => setAddDialog(null)}
        />
      )}
      <DeleteNodeDialog
        open={Boolean(deleteTarget)}
        node={deleteTarget}
        childCount={
          deleteTarget
            ? flatNodes.filter((n) => n.parent_id === deleteTarget.id).length
            : 0
        }
        busy={mutationBusy}
        onClose={() => setDeleteTarget(null)}
        onConfirm={handleDeleteConfirm}
      />
    </div>
  )
}

PlatformCanvas.propTypes = {
  view: PropTypes.oneOf(['structure', 'infrastructure']),
}
