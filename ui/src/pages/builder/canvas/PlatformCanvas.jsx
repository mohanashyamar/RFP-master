import PropTypes from 'prop-types'
import { useCallback, useEffect, useLayoutEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useSafeNavigate } from '../../../hooks/useSafeNavigate'
import { sanitizeInternalPath } from '../../../lib/safe-internal-path'
import { useTenantRoutes } from '../../../hooks/useTenantRoutes'
import {
  Background,
  MiniMap,
  ReactFlow,
  useEdgesState,
  useNodesState,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { toast } from 'sonner'
import { useOrg } from '../../../context/OrgContext'
import { useOrgRole } from '../../../hooks/useOrgRole'
import { OrgIngestDlqPanel } from '../../tenant/OrgIngestDlqPanel'
import { useWorkspaceStructure } from '../../../hooks/useApiQuery'
import { useStructureMutations } from '../../../hooks/useStructureMutations'
import { isStructureFloating } from '../../studio/structure-floating'
import { buildNodesById } from '../../studio/structure-utils'
import { patchOrganization } from '../../../studio/workspace-api'
import {
  getPlatformDesign,
  listCredentials,
  resetPlatformDesign,
  savePlatformDesign,
  saveCredential,
  testCredential,
  deleteCredential,
} from '../../../studio/builder-api'
import { listModelsForRole } from '../../../studio/model-catalog-api'
import {
  clearCanvasPositions,
  getCanvasStorageKey,
  loadCanvasPositions,
  saveCanvasPositions,
} from '../../../lib/canvas-persistence'
import { buildReactFlowData } from './platformCanvasLayout'
import { CanvasToolbar } from './CanvasToolbar'
import { StructureEditorShell } from './StructureEditorShell'
import { InfraAccordion, NodeDetailPanel } from './PlatformSidePanels'
import {
  DRAG_REPARENT_MIN_PX,
  findOverlappedNode,
  findReparentTarget,
  isValidHierarchyConnect,
} from './canvas-reparent'
import { canDropOnParent, describeInvalidPlacement } from '../../studio/structure-rules-utils'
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
import { ConfirmModal } from '../../../components/ConfirmModal'
import { isEditableTarget } from '../../../lib/keyboard-guards'
import { useOrganizationStructureSelection } from '../OrganizationStructureContext'
import { getStoredValue, setStoredValue } from '../../../lib/product-storage-keys.js'

const CANVAS_STORAGE_KEY = getCanvasStorageKey('platform', 2)
const COMPACT_LAYOUT_TOAST_SUFFIX = 'structure-compact-layout-toast'

const NODE_TYPES = {
  organization: OrgNode,
  division: DivisionNode,
  team: TeamNode,
  collection: CollectionNode,
}

const EDGE_TYPES = {
  hierarchy: HierarchyEdge,
}

const MINIMAP_NODE_COLORS = {
  organization: '#475569',
  division: '#6366f1',
  team: '#818cf8',
  collection: '#3b82f6',
}

const MINIMAP_NODE_COLOR_DEFAULT = '#94a3b8'

function getMinimapNodeColor(node) {
  return MINIMAP_NODE_COLORS[node.type] ?? MINIMAP_NODE_COLOR_DEFAULT
}

// --- Main canvas ---
export function PlatformCanvas({ view = 'structure' }) {
  const showStructure = view === 'structure'
  const showInfrastructure = view === 'infrastructure'
  const compactChrome = showStructure
  const routes = useTenantRoutes()
  const navigate = useSafeNavigate(routes.home)
  const { organizations, activeOrgId, setActiveOrgId } = useOrg()
  const canvasOrgId = activeOrgId
  const { canManageStructure, canManageMembers } = useOrgRole(canvasOrgId)
  const structureReadOnly = !canManageStructure
  const structureReadOnlyRef = useRef(structureReadOnly)
  structureReadOnlyRef.current = structureReadOnly

  // Workspace structure (hierarchy)
  const {
    data: structureData,
    isLoading: structureLoading,
    error: structureError,
    refetch: refetchStructure,
  } = useWorkspaceStructure(canvasOrgId)
  const { selectedNodeId, setSelectedNodeId } = useOrganizationStructureSelection()
  const mutations = useStructureMutations()
  const [searchParams, setSearchParams] = useSearchParams()
  const urlNodeId = searchParams.get('node') || ''

  useEffect(() => {
    if (!showStructure || !urlNodeId) return
    setSelectedNodeId((current) => (current === urlNodeId ? current : urlNodeId))
  }, [showStructure, urlNodeId, setSelectedNodeId])

  useEffect(() => {
    if (!showStructure) return
    if ((selectedNodeId || '') === urlNodeId) return
    const next = new URLSearchParams(searchParams)
    if (selectedNodeId) next.set('node', selectedNodeId)
    else next.delete('node')
    setSearchParams(next, { replace: true })
  }, [selectedNodeId, showStructure, urlNodeId, searchParams, setSearchParams])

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
  const [selectedEdgeId, setSelectedEdgeId] = useState(null)
  const [addDialog, setAddDialog] = useState(null)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [dropTargetId, setDropTargetId] = useState(null)
  const [confirmDialog, setConfirmDialog] = useState(null)
  const [canvasHelpOpen, setCanvasHelpOpen] = useState(false)
  const [canvasHeight, setCanvasHeight] = useState('calc(100vh - 9rem)')
  const chromeRef = useRef(null)
  const hadDropTargetRef = useRef(false)
  const dragStartRef = useRef(null)
  const savedPositionsRef = useRef(null)
  const structureSnapshotRef = useRef('')
  const rfInstanceRef = useRef(null)
  const canvasAreaRef = useRef(null)
  const fitDebounceRef = useRef(null)

  // Load saved canvas positions from localStorage once
  useEffect(() => {
    savedPositionsRef.current = loadCanvasPositions(CANVAS_STORAGE_KEY) || {}
  }, [])

  // Load infrastructure design
  const refreshInfraModels = useCallback(async () => {
    if (!canvasOrgId) return
    const [emb, rnk] = await Promise.all([
      listModelsForRole('embedding', { orgId: canvasOrgId }),
      listModelsForRole('rerank', { orgId: canvasOrgId }),
    ])
    setOfflineModels({ embedding: emb.models || [], rerank: rnk.models || [] })
  }, [canvasOrgId])

  useEffect(() => {
    if (!canvasOrgId) return
    Promise.all([
      getPlatformDesign(canvasOrgId),
      listModelsForRole('embedding', { orgId: canvasOrgId }),
      listModelsForRole('rerank', { orgId: canvasOrgId }),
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
  const structureIssues = structureData?.issues ?? []
  const unplacedCount = structureData?.unplaced_count ?? 0
  const unplacedNodeIds = structureData?.unplaced_node_ids ?? []
  const flatNodes = structure?.nodes ?? []
  const tree = structure?.tree ?? []
  const organization = structure?.organization
  const structureRules = structure?.rules
  const structureLayoutKey =
    flatNodes.length === 0
      ? ''
      : `${JSON.stringify(tree)}::${flatNodes
          .map((n) => {
            const floating = isStructureFloating(n) ? '1' : '0'
            return `${n.id}|${n.display_name}|${n.parent_id ?? ''}|${n.type}|${floating}`
          })
          .join(';')}`
  const nodesById = useMemo(() => buildNodesById(flatNodes), [flatNodes])
  const fitViewOptions = useMemo(() => {
    const compactGraph = flatNodes.length <= 8
    return {
      padding: compactGraph ? 0.12 : 0.15,
      maxZoom: compactGraph ? 1.3 : 1.5,
      minZoom: 0.25,
    }
  }, [flatNodes.length])

  const scheduleStructureFit = useCallback(() => {
    requestAnimationFrame(() => {
      const inst = rfInstanceRef.current
      if (!inst || inst.getNodes().length === 0) return
      inst.fitView({ ...fitViewOptions, duration: 200 })
    })
  }, [fitViewOptions])

  const mutationsRef = useRef(mutations)
  mutationsRef.current = mutations
  const nodesByIdRef = useRef(nodesById)
  nodesByIdRef.current = nodesById
  const callbacksRef = useRef({})
  callbacksRef.current = {
    onRenameOrg: async (newName) => {
      if (structureReadOnlyRef.current) return
      try {
        await patchOrganization({ display_name: newName })
        mutationsRef.current.invalidate()
      } catch (e) {
        toast.error(e.message)
      }
    },
    onRenameNode: (nodeId, newName) => {
      if (structureReadOnlyRef.current) return
      mutationsRef.current.updateNode.mutate({ nodeId, body: { display_name: newName } })
    },
    onAddChild: (parentId, childType) => {
      if (structureReadOnlyRef.current) return
      setAddDialog({ parentId, childType })
    },
    onDelete: (nodeId) => {
      if (structureReadOnlyRef.current) return
      const n = nodesByIdRef.current[nodeId]
      if (n && n.type !== 'organization') setDeleteTarget(n)
    },
    onOpenLibrary: (projectId) =>
      navigate(sanitizeInternalPath(routes.libraryDocuments(projectId), routes.libraries)),
    onReparent: (childId, parentId) => {
      if (structureReadOnlyRef.current) return
      if (!childId || !parentId) return
      mutationsRef.current.moveNode.mutateAsync({
        nodeId: childId,
        body: { parent_id: parentId, sort_order: 0 },
      })
    },
    onDisconnectLink: (childId) => {
      if (!childId) return
      callbacksRef.current.handleDetachNode(childId)
    },
    handleDetachNode: async (childId) => {
      if (structureReadOnlyRef.current) return
      const child = nodesByIdRef.current[childId]
      if (!child || child.type === 'organization') return
      if (!child.parent_id || isStructureFloating(child)) {
        setSelectedEdgeId(null)
        setEdges((eds) => eds.filter((e) => e.target !== childId))
        toast.info('This node is already unlinked. Draw a connection to place it.')
        return
      }
      try {
        await mutationsRef.current.detachNode.mutateAsync({ nodeId: childId })
        setSelectedEdgeId(null)
        setEdges((eds) => eds.filter((e) => e.target !== childId))
        toast.success('Link removed. Draw a connection to place this node.')
      } catch (err) {
        const message = err?.message || 'Failed to remove hierarchy link'
        console.error(`Structure detach failed: ${message}`)
      }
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
      onDisconnectLink: (childId) => callbacksRef.current.onDisconnectLink(childId),
    }),
    [],
  )

  // Sync structure → ReactFlow nodes/edges (keyed by layout, not array reference)
  useEffect(() => {
    if (!structure) return
    if (structureLayoutKey === structureSnapshotRef.current) return
    structureSnapshotRef.current = structureLayoutKey

    const liveIds = new Set(flatNodes.map((n) => n.id))
    if (savedPositionsRef.current) {
      const pruned = Object.fromEntries(
        Object.entries(savedPositionsRef.current).filter(([id]) => liveIds.has(id)),
      )
      savedPositionsRef.current = pruned
      saveCanvasPositions(
        CANVAS_STORAGE_KEY,
        Object.entries(pruned).map(([id, position]) => ({ id, position })),
      )
    }
    if (selectedNodeId && !liveIds.has(selectedNodeId)) {
      setSelectedNodeId(null)
    }

    const { rfNodes, rfEdges, discardedStretchedSaved } = buildReactFlowData(
      flatNodes,
      tree,
      nodeCallbacks,
      savedPositionsRef.current,
      structureRules,
    )
    if (discardedStretchedSaved) {
      const compact = Object.fromEntries(rfNodes.map((n) => [n.id, n.position]))
      savedPositionsRef.current = compact
      saveCanvasPositions(
        CANVAS_STORAGE_KEY,
        Object.entries(compact).map(([id, position]) => ({ id, position })),
      )
      if (!getStoredValue(sessionStorage, COMPACT_LAYOUT_TOAST_SUFFIX)) {
        toast.info(
          'Applied compact layout. Use Reset layout on the canvas if you had custom positions.',
        )
        setStoredValue(sessionStorage, COMPACT_LAYOUT_TOAST_SUFFIX, '1')
      }
    }
    setNodes(rfNodes)
    setEdges(rfEdges)
    scheduleStructureFit()
  }, [
    structure,
    structureLayoutKey,
    flatNodes,
    tree,
    nodeCallbacks,
    structureRules,
    selectedNodeId,
    setSelectedNodeId,
    setNodes,
    setEdges,
    scheduleStructureFit,
  ])

  const mutationBusy =
    mutations.createNode.isPending
    || mutations.deleteNode.isPending
    || mutations.moveNode.isPending
    || mutations.detachNode.isPending
    || mutations.updateNode.isPending

  useEffect(() => {
    setEdges((eds) => {
      let changed = false
      const next = eds.map((e) => {
        if (e.data?.detachDisabled === mutationBusy) return e
        changed = true
        return { ...e, data: { ...e.data, detachDisabled: mutationBusy } }
      })
      return changed ? next : eds
    })
  }, [mutationBusy, setEdges])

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
      ...savedPositionsRef.current,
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
      const child = nodesByIdRef.current[childId]
      if (child?.parent_id === parentId) {
        toast.info('This node is already under that parent.')
        return
      }
      try {
        await mutations.moveNode.mutateAsync({
          nodeId: childId,
          body: { parent_id: parentId, sort_order: 0 },
        })
      } catch (err) {
        const message = err?.message || 'Failed to update hierarchy'
        console.error(`Structure reparent failed: ${message}`)
      }
    },
    [mutations],
  )

  const onConnect = useCallback(
    (connection) => {
      if (structureReadOnlyRef.current) return
      const { source, target } = connection
      const child = nodesById[target]
      const parent = nodesById[source]
      if (!child || !parent) return
      if (!isValidHierarchyConnect({ sourceId: source, targetId: target, nodesById, structureRules })) {
        toast.error(describeInvalidPlacement(child.type, parent.type))
        return
      }
      handleStructureReparent(target, source)
    },
    [nodesById, structureRules, handleStructureReparent],
  )

  const onReconnect = useCallback(
    (_oldEdge, newConnection) => {
      if (structureReadOnlyRef.current) return
      const source = newConnection.source
      const target = newConnection.target
      if (!source || !target) {
        toast.info('Release on a valid parent node to reconnect.')
        return
      }
      if (!isValidHierarchyConnect({ sourceId: source, targetId: target, nodesById, structureRules })) {
        const child = nodesById[target]
        const parent = nodesById[source]
        if (child && parent) {
          toast.error(describeInvalidPlacement(child.type, parent.type))
        }
        return
      }
      handleStructureReparent(target, source)
    },
    [nodesById, structureRules, handleStructureReparent],
  )

  const onNodeDragStart = useCallback((evt, node) => {
    dragStartRef.current = { id: node.id, x: evt.clientX, y: evt.clientY }
  }, [])

  const detachEdgeLink = useCallback(
    (edgeId) => {
      const edge = edges.find((e) => e.id === edgeId)
      if (!edge?.target) return
      const child = nodesById[edge.target]
      if (!child?.parent_id || child.parent_id !== edge.source || isStructureFloating(child)) {
        setSelectedEdgeId(null)
        setEdges((eds) => eds.filter((e) => e.id !== edgeId))
        if (child && child.type !== 'organization') {
          toast.info('This node is already unlinked. Draw a connection to place it.')
        }
        return
      }
      callbacksRef.current.handleDetachNode(edge.target)
    },
    [edges, nodesById, setEdges],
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
      hadDropTargetRef.current = Boolean(targetId)
    },
    [nodes, nodesById, structureRules],
  )

  const onNodeDragStop = useCallback(
    (evt, node) => {
      setDropTargetId(null)
      const start = dragStartRef.current
      dragStartRef.current = null
      const movedEnough =
        start
        && start.id === node.id
        && (Math.abs(evt.clientX - start.x) > DRAG_REPARENT_MIN_PX
          || Math.abs(evt.clientY - start.y) > DRAG_REPARENT_MIN_PX)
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
      const dragged = nodesById[node.id]
      if (newParentId && newParentId !== dragged?.parent_id) {
        if (structureReadOnlyRef.current) {
          persistNodePosition(node)
          return
        }
        handleStructureReparent(node.id, newParentId)
      } else if (movedEnough && dragged) {
        const overlapped = findOverlappedNode({ draggedNode: node, rfNodes: nodes, nodesById })
        if (isStructureFloating(dragged)) {
          toast.info(
            'Drag this node onto a valid parent (organization, division, or team) to place it.',
          )
        } else if (overlapped && !canDropOnParent(structureRules, dragged.type, overlapped.type)) {
          toast.error(describeInvalidPlacement(dragged.type, overlapped.type))
        }
      }
      hadDropTargetRef.current = false
      persistNodePosition(node)
    },
    [nodes, nodesById, structureRules, persistNodePosition, handleStructureReparent],
  )

  useLayoutEffect(() => {
    if (!showStructure || compactChrome) return undefined
    const el = chromeRef.current
    if (!el) return undefined
    const updateHeight = () => {
      const top = el.getBoundingClientRect().bottom
      setCanvasHeight(`calc(100vh - ${Math.ceil(top)}px)`)
    }
    updateHeight()
    const observer = new ResizeObserver(updateHeight)
    observer.observe(el)
    return () => observer.disconnect()
  }, [showStructure, compactChrome, structureError, organizations.length, structureRules?.flexible])

  const applyFlowLayout = useCallback(
    (savedOverride) => {
      if (!structure) return
      const { rfNodes, rfEdges, discardedStretchedSaved } = buildReactFlowData(
        flatNodes,
        tree,
        nodeCallbacks,
        savedOverride ?? savedPositionsRef.current,
        structureRules,
      )
      if (discardedStretchedSaved) {
        const compact = Object.fromEntries(rfNodes.map((n) => [n.id, n.position]))
        savedPositionsRef.current = compact
        saveCanvasPositions(
          CANVAS_STORAGE_KEY,
          Object.entries(compact).map(([id, position]) => ({ id, position })),
        )
      }
      setNodes(rfNodes)
      setEdges(rfEdges)
    },
    [structure, flatNodes, tree, nodeCallbacks, structureRules, setNodes, setEdges],
  )

  const handleFitView = useCallback(() => {
    rfInstanceRef.current?.fitView({ ...fitViewOptions, duration: 200 })
  }, [fitViewOptions])

  const handleZoomIn = useCallback(() => {
    rfInstanceRef.current?.zoomIn({ duration: 150 })
  }, [])

  const handleZoomOut = useCallback(() => {
    rfInstanceRef.current?.zoomOut({ duration: 150 })
  }, [])

  const handleAutoLayout = useCallback(() => {
    clearCanvasPositions(CANVAS_STORAGE_KEY)
    savedPositionsRef.current = {}
    structureSnapshotRef.current = ''
    applyFlowLayout({})
    toast.success('Applied hierarchy layout.')
    requestAnimationFrame(() => handleFitView())
  }, [applyFlowLayout, handleFitView])

  const handleResetLayout = useCallback(() => {
    handleAutoLayout()
  }, [handleAutoLayout])

  const handleTreeSelect = useCallback(
    (nodeId) => {
      setSelectedNodeId(nodeId)
      requestAnimationFrame(() => {
        rfInstanceRef.current?.fitView({
          nodes: [{ id: nodeId }],
          padding: 0.2,
          maxZoom: 1,
          duration: 200,
        })
      })
    },
    [setSelectedNodeId],
  )

  useEffect(() => {
    if (!showStructure || !compactChrome) return undefined
    const el = canvasAreaRef.current
    if (!el) return undefined
    const observer = new ResizeObserver(() => {
      clearTimeout(fitDebounceRef.current)
      fitDebounceRef.current = setTimeout(() => {
        scheduleStructureFit()
      }, 250)
    })
    observer.observe(el)
    return () => {
      observer.disconnect()
      clearTimeout(fitDebounceRef.current)
    }
  }, [showStructure, compactChrome, scheduleStructureFit])

  const handleTreeMove = useCallback(
    (nodeId, body) => {
      if (structureReadOnlyRef.current) return Promise.resolve()
      return mutations.moveNode.mutateAsync({ nodeId, body })
    },
    [mutations.moveNode],
  )

  // Delete key on selected node or edge
  useEffect(() => {
    const handler = (e) => {
      if (e.key !== 'Delete' && e.key !== 'Backspace') return
      if (isEditableTarget(document.activeElement)) return
      if (mutationBusy || structureReadOnlyRef.current) return
      if (selectedEdgeId) {
        e.preventDefault()
        detachEdgeLink(selectedEdgeId)
        return
      }
      if (selectedNodeId) {
        const n = nodesById[selectedNodeId]
        if (n && n.type !== 'organization') setDeleteTarget(n)
      }
    }
    globalThis.addEventListener('keydown', handler)
    return () => globalThis.removeEventListener('keydown', handler)
  }, [selectedNodeId, selectedEdgeId, nodesById, mutationBusy, detachEdgeLink])

  // Create node handler
  const handleAddConfirm = async (fields) => {
    if (!addDialog) return
    try {
      const result = await mutations.createNode.mutateAsync({
        type: addDialog.childType,
        display_name: fields.display_name,
        parent_id: addDialog.parentId,
        ...(fields.project_id && { project_id: fields.project_id }),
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
    const targetId = deleteTarget.id
    try {
      await mutations.deleteNode.mutateAsync({
        nodeId: targetId,
        options: { cascade, hardProject },
      })
    } catch (err) {
      const message = err?.message || ''
      if (!/not found/i.test(message)) return
    }
    setDeleteTarget(null)
    if (selectedNodeId === targetId) setSelectedNodeId(null)
  }

  const handleInfraSave = async () => {
    if (structureReadOnly) return
    setInfraBusy(true)
    setInfraError('')
    try {
      const res = await savePlatformDesign(design, true, canvasOrgId)
      if (res.status === 'blocked') {
        const messages = (res.issues || []).map((issue) => issue.message).filter(Boolean).join(' ')
        setInfraError(messages || 'Save blocked by validation issues.')
        toast.error(messages || 'Could not apply organization defaults.')
        return
      }
      setInfraPostSaveHint(res.post_save_hint || 'ready')
      toast.success('Organization defaults saved.')
    } catch (e) {
      const issueMessages = (e.body?.issues || [])
        .map((issue) => issue.message)
        .filter(Boolean)
        .join(' ')
      const message = issueMessages || e.message || 'Save failed.'
      setInfraError(message)
      toast.error(message)
    } finally {
      setInfraBusy(false)
    }
  }

  const handleInfraReset = async () => {
    setConfirmDialog({
      message: 'Reset organization defaults to product defaults?',
      confirmLabel: 'Reset defaults',
      confirmClassName:
        'px-4 py-2 text-sm font-medium text-white bg-amber-600 hover:bg-amber-700 rounded-lg',
      onConfirm: async () => {
        setConfirmDialog(null)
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
      },
    })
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
    setConfirmDialog({
      message: 'Delete this credential? Designs referencing it will need a new key.',
      confirmLabel: 'Delete credential',
      onConfirm: async () => {
        setConfirmDialog(null)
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
      },
    })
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

  const onSelectionChange = useCallback(
    ({ nodes: selNodes, edges: selEdges }) => {
      if (selNodes.length > 0) {
        setSelectedNodeId(selNodes[0].id)
        setSelectedEdgeId(null)
      } else if (selEdges.length > 0) {
        setSelectedEdgeId(selEdges[0].id)
        setSelectedNodeId(null)
      } else {
        setSelectedNodeId(null)
        setSelectedEdgeId(null)
      }
    },
    [setSelectedNodeId],
  )

  const onPaneClick = useCallback(() => {
    setSelectedNodeId(null)
    setSelectedEdgeId(null)
  }, [setSelectedNodeId])

  if (structureLoading) {
    return (
      <div className="flex items-center justify-center h-64 text-slate-400 text-sm">
        Loading workspace structure…
      </div>
    )
  }

  if (structureError && showStructure) {
    return (
      <div className="flex flex-col items-center justify-center gap-4 h-64 px-6 text-center">
        <p className="text-sm text-red-700 font-medium">Could not load organization structure</p>
        <p className="text-sm text-slate-600 max-w-md">{structureError.message}</p>
        <button
          type="button"
          onClick={() => refetchStructure()}
          className="px-4 py-2 text-sm font-medium text-white bg-indigo-600 hover:bg-indigo-700 rounded-lg"
        >
          Retry
        </button>
      </div>
    )
  }

  const onlyOrgRoot =
    showStructure && flatNodes.length === 1 && flatNodes[0]?.type === 'organization'

  return (
    <div className={`flex flex-col ${compactChrome ? 'flex-1 min-h-0' : ''}`}>
      <div ref={chromeRef}>
      {!compactChrome && <SetupGuideStrip {...guideStates} />}
      {organizations.length > 1 && (
        <div className="px-4 py-2 border-b border-slate-200 bg-white flex items-center gap-2">
          <label htmlFor="platform-org-select" className="text-xs text-slate-500 font-medium">
            Organization
          </label>
          <select
            id="platform-org-select"
            value={canvasOrgId}
            onChange={(e) => setActiveOrgId(e.target.value).catch(() => {})}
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

      {showStructure && unplacedCount > 0 && (
        <div
          className="px-4 py-2 border-b border-amber-200 bg-amber-50 text-sm text-amber-950"
          role="alert"
        >
          <p className="font-medium">
            {unplacedCount}
            {' '}
            node
            {unplacedCount === 1 ? '' : 's'}
            {' '}
            need placement before org query and ingest.
          </p>
          <p className="text-xs mt-1 text-amber-900">
            Connect each unplaced node under the organization, a division, or a team on the canvas.
            Canvas layout is saved locally; hierarchy updates when you connect or remove links.
          </p>
          {unplacedNodeIds.length > 0 && (
            <div className="flex flex-wrap gap-1.5 mt-2">
              {unplacedNodeIds.map((nodeId) => {
                const n = nodesById[nodeId]
                if (!n) return null
                return (
                  <button
                    key={nodeId}
                    type="button"
                    className="text-xs px-2 py-0.5 rounded-full bg-white border border-amber-300 hover:bg-amber-100"
                    onClick={() => handleTreeSelect(nodeId)}
                  >
                    {n.display_name || nodeId}
                  </button>
                )
              })}
            </div>
          )}
        </div>
      )}

      {showStructure && structureIssues.length > 0 && unplacedCount === 0 && (
        <ul className="px-4 py-2 border-b border-red-100 bg-red-50 space-y-1">
          {structureIssues
            .filter((issue) => issue.severity === 'block' && issue.code !== 'WORKSPACE_UNPLACED_NODE')
            .slice(0, 3)
            .map((issue) => (
              <li key={`${issue.code}-${issue.message}`} className="text-xs text-red-900">
                {issue.message}
              </li>
            ))}
        </ul>
      )}

      {(structureError || infraError) && !showStructure && (
        <div className="px-4 py-2 bg-red-50 border-b border-red-200 text-sm text-red-700">
          {structureError?.message || infraError}
        </div>
      )}
      {infraError && showInfrastructure && (
        <div className="px-4 py-2 bg-red-50 border-b border-red-200 text-sm text-red-700">
          {infraError}
        </div>
      )}
      </div>

      {showStructure && (
      <div
        className={`flex overflow-hidden border border-slate-200 rounded-lg bg-white shadow-sm ${
          compactChrome ? 'flex-1 min-h-0' : ''
        }`}
        style={compactChrome ? undefined : { height: canvasHeight }}
      >
        <StructureEditorShell
          tree={tree}
          nodesById={nodesById}
          selectedNodeId={selectedNodeId}
          onSelectNode={handleTreeSelect}
          onMoveNode={handleTreeMove}
          structureRules={structureRules}
          mutationBusy={mutationBusy}
          readOnly={structureReadOnly}
        >
          <div ref={canvasAreaRef} className="flex-1 min-h-0 relative">
            <svg className="absolute w-0 h-0" aria-hidden>
              <defs>
                <marker id="hierarchy-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">
                  <path d="M0,0 L0,6 L6,3 z" fill="#94a3b8" />
                </marker>
              </defs>
            </svg>
            <CanvasToolbar
              onZoomIn={handleZoomIn}
              onZoomOut={handleZoomOut}
              onFitView={handleFitView}
              onAutoLayout={handleAutoLayout}
              onResetLayout={handleResetLayout}
              helpOpen={canvasHelpOpen}
              onHelpOpenChange={setCanvasHelpOpen}
            />
            <ReactFlow
              nodes={nodes}
              edges={edges}
              onNodesChange={onNodesChange}
              onEdgesChange={onEdgesChange}
              nodeTypes={NODE_TYPES}
              edgeTypes={EDGE_TYPES}
              onInit={(instance) => {
                rfInstanceRef.current = instance
                scheduleStructureFit()
              }}
              onPaneClick={onPaneClick}
              onSelectionChange={onSelectionChange}
              onConnect={onConnect}
              onReconnect={onReconnect}
              onNodeDrag={onNodeDrag}
              onNodeDragStart={onNodeDragStart}
              onNodeDragStop={onNodeDragStop}
              nodesConnectable={!structureReadOnly}
              edgesReconnectable={false}
              minZoom={0.2}
              maxZoom={2}
              nodeDragThreshold={5}
              deleteKeyCode={null}
              className="w-full h-full"
            >
              <Background gap={20} color="#e2e8f0" />
              <MiniMap
                position="bottom-right"
                className="!m-3 !rounded-md !border !border-slate-200 !shadow-sm"
                nodeColor={getMinimapNodeColor}
                zoomable
                pannable
              />
            </ReactFlow>
            {onlyOrgRoot && (
              <div
                className="pointer-events-none absolute inset-0 flex items-center justify-center"
                aria-hidden
              >
                <p className="text-sm text-slate-500 bg-white/90 border border-slate-200 rounded-lg px-4 py-2 shadow-sm max-w-xs text-center">
                  Use the + buttons on your organization node to add divisions, teams, or collections.
                </p>
              </div>
            )}
          </div>
        </StructureEditorShell>
        {selectedNodeId && (
          <NodeDetailPanel
            selectedNodeId={selectedNodeId}
            nodesById={nodesById}
            organization={organization}
            mutations={mutations}
            readOnly={structureReadOnly}
            canEditPermissions={canManageMembers}
            onClose={() => setSelectedNodeId(null)}
            onDeleteNode={(node) => setDeleteTarget(node)}
          />
        )}
      </div>
      )}

      {showInfrastructure && canManageMembers && canvasOrgId && (
        <OrgIngestDlqPanel orgId={canvasOrgId} />
      )}

      {showInfrastructure && (
      <>
      <PostSaveHintBanner hint={infraPostSaveHint} active={null} />
      <InfraAccordion
        design={design}
        offlineModels={offlineModels}
        orgId={canvasOrgId}
        busy={infraBusy || mutationBusy}
        readOnly={structureReadOnly}
        defaultOpen
        onBlockChange={(blockId, blockData) =>
          setDesign((prev) => ({ ...prev, blocks: { ...prev?.blocks, [blockId]: blockData } }))
        }
        onSave={handleInfraSave}
        onReset={handleInfraReset}
        credentials={credentials}
        credForm={credForm}
        setCredForm={setCredForm}
        onSaveCredential={handleSaveCredential}
        onTestCredential={handleTestCredential}
        onDeleteCredential={handleDeleteCredential}
        onModelsChanged={refreshInfraModels}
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
      {confirmDialog && (
        <ConfirmModal
          message={confirmDialog.message}
          confirmLabel={confirmDialog.confirmLabel}
          confirmClassName={confirmDialog.confirmClassName}
          onConfirm={confirmDialog.onConfirm}
          onCancel={() => setConfirmDialog(null)}
        />
      )}
    </div>
  )
}

PlatformCanvas.propTypes = {
  view: PropTypes.oneOf(['structure', 'infrastructure']),
}
