import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useEdgesState, useNodesState } from '@xyflow/react'
import { useSafeNavigate } from '../../../hooks/useSafeNavigate'
import { useTenantRoutes } from '../../../hooks/useTenantRoutes'
import { useStructureMutations } from '../../../hooks/useStructureMutations'
import { buildNodesById } from '../../studio/structure-utils'
import { loadCanvasPositions } from '../../../lib/canvas-persistence'
import { exportReactFlowPng, exportReactFlowSvg } from './canvas-export'
import { useOrganizationStructureSelection } from '../OrganizationStructureContext'
import { STRUCTURE_CANVAS_STORAGE_KEY } from './organization-structure-constants'
import { buildStructureLayoutKey } from './structure-layout-key'
import { persistStructureCanvasPositions } from './structure-canvas-persistence'
import { useStructureCanvasLayout } from './useStructureCanvasLayout'
import { useStructureCanvasKeyboard } from './useStructureCanvasKeyboard'
import { useStructureCanvasHistory } from './useStructureCanvasHistory'
import { useStructureCanvasSelection } from './useStructureCanvasSelection'
import { useStructureCanvasCallbacks } from './useStructureCanvasCallbacks'
import { useStructureCanvasStructureSync } from './useStructureCanvasStructureSync'
import { useStructureCanvasDrag } from './useStructureCanvasDrag'
import { useStructureCanvasLayoutActions } from './useStructureCanvasLayoutActions'
import { useStructureCanvasDialogs } from './useStructureCanvasDialogs'

export function useOrganizationStructureCanvas({
  canvasOrgId,
  structureReadOnly,
  compactChrome,
  structureData,
  chromeRef,
  chromeLayoutKey,
  onTreeSelectReady,
}) {
  const routes = useTenantRoutes()
  const navigate = useSafeNavigate(routes.home)
  const structureReadOnlyRef = useRef(structureReadOnly)
  structureReadOnlyRef.current = structureReadOnly

  const { selectedNodeId, setSelectedNodeId } = useOrganizationStructureSelection()
  const mutations = useStructureMutations()
  const [searchParams, setSearchParams] = useSearchParams()
  const urlNodeId = searchParams.get('node') || ''

  useEffect(() => {
    if (!urlNodeId) return
    setSelectedNodeId((current) => (current === urlNodeId ? current : urlNodeId))
  }, [urlNodeId, setSelectedNodeId])

  useEffect(() => {
    if ((selectedNodeId || '') === urlNodeId) return
    const next = new URLSearchParams(searchParams)
    if (selectedNodeId) next.set('node', selectedNodeId)
    else next.delete('node')
    setSearchParams(next, { replace: true })
  }, [selectedNodeId, urlNodeId, searchParams, setSearchParams])

  const [nodes, setNodes, onNodesChange] = useNodesState([])
  const [edges, setEdges, onEdgesChange] = useEdgesState([])
  const savedPositionsRef = useRef(null)
  const [selectedEdgeId, setSelectedEdgeId] = useState(null)
  const [addDialog, setAddDialog] = useState(null)
  const [deleteTarget, setDeleteTarget] = useState(null)
  const [dropTargetId, setDropTargetId] = useState(null)
  const [confirmDialog, setConfirmDialog] = useState(null)
  const [canvasHelpOpen, setCanvasHelpOpen] = useState(false)
  const [spotlightOpen, setSpotlightOpen] = useState(false)
  const [shortcutsOpen, setShortcutsOpen] = useState(false)
  const [contextMenu, setContextMenu] = useState(null)
  const rfInstanceRef = useRef(null)
  const canvasAreaRef = useRef(null)

  useEffect(() => {
    savedPositionsRef.current = loadCanvasPositions(STRUCTURE_CANVAS_STORAGE_KEY) || {}
  }, [])

  const structure = structureData?.structure
  const flatNodes = structure?.nodes ?? []
  const tree = structure?.tree ?? []
  const organization = structure?.organization
  const structureRules = structure?.rules
  const structureLayoutKey = buildStructureLayoutKey(flatNodes, tree)
  const nodesById = useMemo(() => buildNodesById(flatNodes), [flatNodes])

  const {
    recordHistory,
    clearHistory,
    handleCanvasUndo,
    handleCanvasRedo,
    canUndo,
    canRedo,
  } = useStructureCanvasHistory({
    nodes,
    edges,
    setNodes,
    setEdges,
    savedPositionsRef,
    flatNodes,
    moveNode: mutations.moveNode.mutateAsync,
    detachNode: mutations.detachNode.mutateAsync,
    invalidateStructure: mutations.invalidate,
  })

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

  const { callbacksRef, nodeCallbacks, nodesByIdRef } = useStructureCanvasCallbacks({
    structureReadOnlyRef,
    mutations,
    nodesById,
    recordHistory,
    routes,
    navigate,
    setSearchParams,
    setAddDialog,
    setDeleteTarget,
    setSelectedEdgeId,
    setEdges,
  })

  useStructureCanvasStructureSync({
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
    savedPositionsRef,
    scheduleStructureFit,
    clearHistory,
    structureReadOnly,
  })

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

  const persistNodesLayout = useCallback(
    (nds) => persistStructureCanvasPositions(savedPositionsRef, nds),
    [],
  )

  const {
    selectedNodeIds,
    bulkDeleteIds,
    clearBulkDelete,
    onSelectionChange,
    handleCopyLayout,
    handlePasteLayout,
    handleBulkDeleteClick,
  } = useStructureCanvasSelection({
    nodes,
    setNodes,
    nodesById,
    setSelectedNodeId,
    setSelectedEdgeId,
    recordHistory,
    persistNodePositions: persistNodesLayout,
  })

  const {
    onConnect,
    onReconnect,
    onNodeDrag,
    onNodeDragStart,
    onNodeDragStop,
    detachEdgeLink,
  } = useStructureCanvasDrag({
    structureReadOnlyRef,
    nodes,
    edges,
    flatNodes,
    nodesById,
    nodesByIdRef,
    structureRules,
    mutations,
    recordHistory,
    savedPositionsRef,
    setEdges,
    setSelectedEdgeId,
    setDropTargetId,
    callbacksRef,
  })

  const {
    handleFitView,
    handleZoomIn,
    handleZoomOut,
    handleAutoLayout,
    handleResetLayout,
  } = useStructureCanvasLayoutActions({
    structure,
    flatNodes,
    tree,
    nodeCallbacks,
    structureRules,
    savedPositionsRef,
    setNodes,
    setEdges,
    rfInstanceRef,
    fitViewOptions,
    recordHistory,
    structureReadOnly,
  })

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
    onTreeSelectReady?.(handleTreeSelect)
  }, [handleTreeSelect, onTreeSelectReady])

  const spotlightItems = useMemo(
    () =>
      flatNodes.map((node) => ({
        id: node.id,
        label: node.display_name || node.id,
        hint: node.type,
      })),
    [flatNodes],
  )

  const handleExportPng = useCallback(() => {
    exportReactFlowPng(canvasAreaRef.current, 'organization-structure.png')
  }, [])

  const handleExportSvg = useCallback(() => {
    exportReactFlowSvg(canvasAreaRef.current, 'organization-structure.svg')
  }, [])

  const handleSpotlightSelect = useCallback(
    (item) => {
      handleTreeSelect(item.id)
    },
    [handleTreeSelect],
  )

  const onNodeContextMenu = useCallback((event, node) => {
    event.preventDefault()
    setContextMenu({ x: event.clientX, y: event.clientY, nodeId: node.id })
  }, [])

  const contextMenuNode = contextMenu ? nodesById[contextMenu.nodeId] : null

  const { canvasHeight } = useStructureCanvasLayout({
    compactChrome,
    chromeRef,
    chromeLayoutKey,
    structureRules,
    canvasAreaRef,
    scheduleStructureFit,
  })

  useStructureCanvasKeyboard({
    mutationBusy,
    structureReadOnlyRef,
    selectedEdgeId,
    selectedNodeId,
    selectedNodeIds,
    nodesById,
    detachEdgeLink,
    setDeleteTarget,
    onBulkDelete: handleBulkDeleteClick,
    onCopyLayout: handleCopyLayout,
    onPasteLayout: handlePasteLayout,
    onFitView: handleFitView,
    setSpotlightOpen,
    setShortcutsOpen,
    onUndo: handleCanvasUndo,
    onRedo: handleCanvasRedo,
    canUndo,
    canRedo,
  })

  const {
    handleTreeMove,
    handleAddConfirm,
    handleDeleteConfirm,
    handleBulkDeleteConfirm,
  } = useStructureCanvasDialogs({
    structureReadOnlyRef,
    mutations,
    addDialog,
    setAddDialog,
    deleteTarget,
    setDeleteTarget,
    bulkDeleteIds,
    clearBulkDelete,
    selectedNodeId,
    setSelectedNodeId,
  })

  const onPaneClick = useCallback(() => {
    setSelectedNodeId(null)
    setSelectedEdgeId(null)
    setContextMenu(null)
  }, [setSelectedNodeId])

  const onlyOrgRoot = flatNodes.length === 1 && flatNodes[0]?.type === 'organization'

  return {
    nodes,
    edges,
    onNodesChange,
    onEdgesChange,
    tree,
    nodesById,
    organization,
    structureRules,
    selectedNodeId,
    setSelectedNodeId,
    mutations,
    mutationBusy,
    addDialog,
    setAddDialog,
    deleteTarget,
    setDeleteTarget,
    confirmDialog,
    setConfirmDialog,
    canvasHelpOpen,
    setCanvasHelpOpen,
    spotlightOpen,
    setSpotlightOpen,
    shortcutsOpen,
    setShortcutsOpen,
    contextMenu,
    setContextMenu,
    contextMenuNode,
    canvasHeight,
    canvasAreaRef,
    rfInstanceRef,
    scheduleStructureFit,
    handleFitView,
    handleZoomIn,
    handleZoomOut,
    handleAutoLayout,
    handleResetLayout,
    handleTreeSelect,
    handleTreeMove,
    handleExportPng,
    handleExportSvg,
    handleSpotlightSelect,
    spotlightItems,
    onNodeContextMenu,
    onConnect,
    onReconnect,
    onNodeDrag,
    onNodeDragStart,
    onNodeDragStop,
    onSelectionChange,
    onPaneClick,
    handleAddConfirm,
    handleDeleteConfirm,
    handleBulkDeleteConfirm,
    bulkDeleteIds,
    clearBulkDelete,
    selectedNodeIds,
    handleBulkDeleteClick,
    onlyOrgRoot,
    flatNodes,
    callbacksRef,
    structureReadOnly,
    handleCanvasUndo,
    handleCanvasRedo,
    canUndo,
    canRedo,
  }
}
