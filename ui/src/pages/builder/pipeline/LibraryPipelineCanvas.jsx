import PropTypes from 'prop-types'
import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ReactFlow,
  Background,
  Controls,
  useNodesState,
  useEdgesState,
  addEdge,
} from '@xyflow/react'
import { toast } from 'sonner'
import { PostSaveHintBanner } from '../../../components/PostSaveHintBanner'
import {
  assignPromptTemplate,
  getLibraryDesign,
  getLibraryDesignSnapshot,
  resetLibraryDesign,
  saveLibraryDesign,
} from '../../../studio/builder-api'
import { listModelsForRole } from '../../../studio/model-catalog-api'
import { fetchCapabilities } from '../../../studio/api'
import { useOrg } from '../../../context/OrgContext'
import { useCanvasPositions } from '../../../hooks/useCanvasPositions'
import { COPY } from '../../../studio/copy'
import { readTemplateDragId, readPipelineBlockDragId } from '../../../lib/product-storage-keys.js'
import { StudioCanvasShell } from '../canvas/studio/StudioCanvasShell'
import { StudioCanvasToolbar } from '../canvas/studio/StudioCanvasToolbar'
import { StudioBreadcrumb } from '../canvas/studio/StudioBreadcrumb'
import { useCanvasDirtyState } from '../canvas/studio/useCanvasDirtyState'
import { useCanvasHistory } from '../canvas/studio/useCanvasHistory'
import { isEditableTarget } from '../../../lib/keyboard-guards'
import { DesignConflictModal } from '../DesignConflictModal'
import { DesignHistoryDrawer } from '../DesignHistoryDrawer'
import { isDesignVersionConflict, parseDesignConflict } from '../design-version-conflict'
import { exportReactFlowPng, exportReactFlowSvg } from '../canvas/canvas-export'
import { CanvasSpotlight } from '../canvas/CanvasSpotlight'
import { CanvasShortcutsDialog } from '../canvas/CanvasShortcutsDialog'
import { PIPELINE_SHORTCUTS } from '../canvas/canvas-shortcuts'
import { PipelineBlockInspector } from './PipelineBlockInspector'
import { PipelineNodePalette } from './PipelineNodePalette'
import { PipelineBlockNode } from './nodes/PipelineBlockNode'
import { PipelineBlockContextMenu } from './PipelineBlockContextMenu'
import { getPipelineEdgeError, isValidPipelineConnection } from './pipeline-blocks'
import {
  copyPipelineCanvasSelection,
  pastePipelineCanvasPositions,
} from './pipeline-canvas-clipboard'
import {
  buildPipelineEdges,
  buildPipelineNodes,
  getLibraryCanvasScope,
  serializePipelineCanvas,
} from './pipeline-canvas-model'
import { addOptionalBlockToGraph, isOptionalPipelineBlock, removeOptionalBlockFromGraph } from './pipeline-canvas-extensions'
import { listOptionalBlocksOnCanvas } from './pipeline-extension-blocks'
import { resolveGenerationEnabled } from './pipeline-generation'
import { OperateGeneratePreview } from '../OperateGeneratePreview'

const NODE_TYPES = { pipelineBlock: PipelineBlockNode }

export const LibraryPipelineCanvas = ({
  projectId,
  displayName,
  breadcrumbItems,
  onBreadcrumbNavigate,
  onDirtyChange,
}) => {
  const { activeOrgId } = useOrg()
  const [design, setDesign] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [postSaveHint, setPostSaveHint] = useState('')
  const [active, setActive] = useState(null)
  const [selected, setSelected] = useState('ingest')
  const [offlineModels, setOfflineModels] = useState({ embedding: [], rerank: [] })
  const [llmConfigured, setLlmConfigured] = useState(false)
  const [activeTraceStep, setActiveTraceStep] = useState(null)
  const [serverDesignVersion, setServerDesignVersion] = useState(null)
  const [conflict, setConflict] = useState(null)
  const [spotlightOpen, setSpotlightOpen] = useState(false)
  const [shortcutsOpen, setShortcutsOpen] = useState(false)
  const [historyOpen, setHistoryOpen] = useState(false)
  const [contextMenu, setContextMenu] = useState(null)
  const [templateDragActive, setTemplateDragActive] = useState(false)
  const clipboardRef = useRef(null)
  const canvasContainerRef = useRef(null)
  const rfInstanceRef = useRef(null)

  const blocks = design?.blocks || {}
  const overrides = design?.overrides || {}
  const generationEnabled = resolveGenerationEnabled(design)

  const [nodes, setNodes, onNodesChange] = useNodesState([])
  const [edges, setEdges, onEdgesChange] = useEdgesState([])

  const dirtySnapshot = design
  const { isDirty, markClean, resetBaseline } = useCanvasDirtyState(dirtySnapshot)

  useEffect(() => {
    onDirtyChange?.(isDirty)
  }, [isDirty, onDirtyChange])
  const { takeSnapshot, undo, redo, canUndo, canRedo, clearHistory } = useCanvasHistory()

  const historyState = useCallback(
    () => ({ design, nodes, edges }),
    [design, nodes, edges],
  )

  const applyHistoryState = useCallback(
    (state) => {
      if (!state) return
      setDesign(state.design)
      if (state.nodes) setNodes(state.nodes)
      if (state.edges) setEdges(state.edges)
    },
    [setNodes, setEdges],
  )

  const handleUndo = useCallback(() => {
    applyHistoryState(undo(historyState()))
  }, [applyHistoryState, undo, historyState])

  const handleRedo = useCallback(() => {
    applyHistoryState(redo(historyState()))
  }, [applyHistoryState, redo, historyState])

  const canvasScope = projectId ? getLibraryCanvasScope(projectId) : null
  useCanvasPositions(nodes, canvasScope, design?.design_version)

  const refresh = useCallback(async () => {
    if (!projectId) return
    const [data, embed, rerank, cap] = await Promise.all([
      getLibraryDesign(projectId),
      listModelsForRole('embedding', { orgId: activeOrgId }),
      listModelsForRole('rerank', { orgId: activeOrgId }),
      fetchCapabilities().catch(() => ({ llm_configured: false })),
    ])
    setDesign(data.design)
    setServerDesignVersion(data.designVersion ?? data.design?.design_version ?? 1)
    setActive(data.active || null)
    setOfflineModels({ embedding: embed.models || [], rerank: rerank.models || [] })
    setLlmConfigured(Boolean(cap.llm_configured))
    resetBaseline(data.design)
    clearHistory()
  }, [projectId, activeOrgId, resetBaseline, clearHistory])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  useEffect(() => {
    if (!projectId || !design) return
    setNodes(
      buildPipelineNodes(design, selected, projectId, { templateDropActive: templateDragActive }),
    )
    setEdges(buildPipelineEdges(design.canvas?.edges))
  }, [design, selected, projectId, templateDropActive, setNodes, setEdges])

  const persistDesign = async (payload, options = {}) => {
    const res = await saveLibraryDesign(projectId, payload, true, {
      expectedVersion: options.force ? undefined : serverDesignVersion,
      force: options.force,
    })
    setServerDesignVersion(res.designVersion ?? payload.design_version)
    setDesign((prev) => ({ ...prev, design_version: res.designVersion ?? prev?.design_version }))
    setMessage(res.applied ? COPY.saveSettings + ' — settings active.' : 'Saved (not applied — fix validation issues).')
    setPostSaveHint(res.post_save_hint || 'ready')
    setActive(res.active || null)
    markClean()
    if (res.issues?.length) {
      const blocked = res.issues.filter((i) => i.severity === 'block')
      if (blocked.length) setError(blocked.map((i) => i.message).join(' '))
    }
    setConflict(null)
  }

  const handleSave = async (options = {}) => {
    if (!projectId || !design) return
    setBusy(true)
    setError('')
    setMessage('')
    setPostSaveHint('')
    try {
      const canvas = serializePipelineCanvas(nodes, edges)
      const payload = {
        ...design,
        project_id: projectId,
        canvas,
      }
      await persistDesign(payload, options)
    } catch (e) {
      if (isDesignVersionConflict(e)) {
        const parsed = parseDesignConflict(e)
        if (parsed) {
          setConflict(parsed)
          setError('')
          return
        }
      }
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleReset = async () => {
    if (!projectId) return
    if (!globalThis.confirm('Reset all pipeline settings to defaults for this library?')) return
    setBusy(true)
    setError('')
    try {
      const res = await resetLibraryDesign(projectId)
      await refresh()
      setMessage('Reset to defaults.')
      setPostSaveHint(res.post_save_hint || 'ready')
      setActive(res.active || null)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const updateBlock = useCallback((blockId, patch) => {
    takeSnapshot(historyState())
    setDesign((d) => ({
      ...d,
      blocks: {
        ...d.blocks,
        [blockId]: { ...d.blocks?.[blockId], ...patch },
      },
    }))
  }, [takeSnapshot, historyState])

  const onConnect = useCallback(
    (connection) => {
      if (!isValidPipelineConnection(connection, edges)) {
        const msg = getPipelineEdgeError(connection.source, connection.target)
        if (msg) toast.error(msg)
        return
      }
      takeSnapshot(historyState())
      setEdges((eds) => addEdge({ ...connection, id: `e-${connection.source}-${connection.target}` }, eds))
    },
    [edges, setEdges, takeSnapshot, historyState],
  )

  const isValidConnection = useCallback(
    (connection) => isValidPipelineConnection(connection, edges),
    [edges],
  )

  const onNodeDragStop = useCallback(() => {
    takeSnapshot(historyState())
  }, [takeSnapshot, historyState])

  useEffect(() => {
    const onKeyDown = (event) => {
      if (isEditableTarget(event.target)) return
      const mod = event.metaKey || event.ctrlKey
      if (mod && event.key === 's') {
        event.preventDefault()
        handleSave()
        return
      }
      if (mod && event.key === 'z' && !event.shiftKey) {
        event.preventDefault()
        handleUndo()
        return
      }
      if (mod && (event.key === 'y' || (event.key === 'z' && event.shiftKey))) {
        event.preventDefault()
        handleRedo()
        return
      }
      if (mod && event.key.toLowerCase() === 'k') {
        event.preventDefault()
        setSpotlightOpen(true)
        return
      }
      if (mod && event.key === 'c') {
        const clip = copyPipelineCanvasSelection(nodes)
        if (clip) {
          event.preventDefault()
          clipboardRef.current = clip
          toast.success('Copied node layout.')
        }
        return
      }
      if (mod && event.key === 'v') {
        if (clipboardRef.current) {
          event.preventDefault()
          takeSnapshot(historyState())
          pastePipelineCanvasPositions(clipboardRef.current, nodes, setNodes)
        }
        return
      }
      if (mod && event.shiftKey && event.key.toLowerCase() === 'f') {
        event.preventDefault()
        handleFitView()
        return
      }
      if (event.key === '?' && !mod) {
        event.preventDefault()
        setShortcutsOpen(true)
      }
    }
    globalThis.addEventListener('keydown', onKeyDown)
    return () => globalThis.removeEventListener('keydown', onKeyDown)
  }, [handleSave, handleUndo, handleRedo, nodes, setNodes, takeSnapshot, historyState])

  const onNodeContextMenu = useCallback((event, node) => {
    event.preventDefault()
    setContextMenu({
      x: event.clientX,
      y: event.clientY,
      blockId: node.id,
      label: node.data?.label,
    })
  }, [])

  const handleFitBlock = useCallback((blockId) => {
    const inst = rfInstanceRef.current
    if (inst) {
      inst.fitView({ nodes: [{ id: blockId }], padding: 0.35, duration: 200 })
    }
  }, [])

  const handleCanvasDragOver = (event) => {
    event.preventDefault()
    if (readTemplateDragId(event.dataTransfer)) {
      setTemplateDragActive(true)
    }
  }

  const handleCanvasDragLeave = (event) => {
    if (!event.currentTarget.contains(event.relatedTarget)) {
      setTemplateDragActive(false)
    }
  }

  const handleCanvasDrop = async (event) => {
    event.preventDefault()
    setTemplateDragActive(false)
    if (handlePaletteBlockDrop(event)) return
    if (!projectId) return
    const templateId = readTemplateDragId(event.dataTransfer)
    const cleanTemplateId = String(templateId || '').trim()
    if (!cleanTemplateId) return
    const container = canvasContainerRef.current
    const generatorNode = nodes.find((node) => node.id === 'generator')
    if (!container || !generatorNode) return
    const bounds = container.getBoundingClientRect()
    const pointerX = event.clientX - bounds.left
    const pointerY = event.clientY - bounds.top
    const nodeWidth = generatorNode.measured?.width || generatorNode.width || 120
    const nodeHeight = generatorNode.measured?.height || generatorNode.height || 56
    const withinX = pointerX >= generatorNode.position.x && pointerX <= generatorNode.position.x + nodeWidth
    const withinY = pointerY >= generatorNode.position.y && pointerY <= generatorNode.position.y + nodeHeight
    if (!withinX || !withinY) {
      setError('Drop the template on the Generator node.')
      return
    }
    setBusy(true)
    setError('')
    try {
      const assigned = await assignPromptTemplate(projectId, cleanTemplateId)
      updateBlock('generator', {
        template_id: assigned.template_id,
        prompts: {
          ...blocks.generator?.prompts,
          answer_system: assigned.answer_system || blocks.generator?.prompts?.answer_system,
          user_template: assigned.user_template || blocks.generator?.prompts?.user_template,
        },
      })
      setMessage(`Assigned template: ${assigned.template_label || assigned.template_id}`)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleFitView = () => {
    const inst = rfInstanceRef.current
    if (inst) inst.fitView({ padding: 0.2, duration: 200 })
  }

  const handleTraceDone = (payload) => {
    const traces = payload?.traces
    if (!traces?.length) {
      setActiveTraceStep(null)
      return
    }
    const last = traces[traces.length - 1]
    setActiveTraceStep(last.name)
    globalThis.setTimeout(() => setActiveTraceStep(null), 2000)
  }

  const handleExportPng = () => {
    exportReactFlowPng(canvasContainerRef.current, `${projectId || 'pipeline'}-canvas.png`)
  }

  const handleExportSvg = () => {
    exportReactFlowSvg(canvasContainerRef.current, `${projectId || 'pipeline'}-canvas.svg`)
  }

  const spotlightItems = useMemo(
    () =>
      nodes.map((node) => ({
        id: node.id,
        label: node.data?.label || node.id,
        hint: node.data?.blockId || node.id,
      })),
    [nodes],
  )

  const handleSpotlightSelect = (item) => {
    setSelected(item.id)
    const inst = rfInstanceRef.current
    if (inst) {
      inst.fitView({ nodes: [{ id: item.id }], padding: 0.3, duration: 200 })
    }
  }

  const handleRestoreSnapshot = async (snapshotId) => {
    if (!projectId) return
    setBusy(true)
    setError('')
    try {
      const data = await getLibraryDesignSnapshot(projectId, snapshotId)
      if (!data?.design) {
        setError('Snapshot did not contain design data.')
        return
      }
      takeSnapshot(historyState())
      setDesign(data.design)
      setHistoryOpen(false)
      setMessage(`Restored snapshot: ${data.name || snapshotId}`)
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const optionalOnCanvas = useMemo(() => {
    const ids = new Set(listOptionalBlocksOnCanvas(design).map((b) => b.id))
    nodes.forEach((n) => {
      if (n.data?.optional) ids.add(n.id)
    })
    return [...ids]
  }, [design, nodes])

  const handleRemoveOptionalBlock = useCallback(
    (blockId) => {
      if (!isOptionalPipelineBlock(blockId)) return
      takeSnapshot(historyState())
      const result = removeOptionalBlockFromGraph({ blockId, nodes, edges })
      const canvas = serializePipelineCanvas(result.nodes, result.edges)
      setDesign((d) => ({ ...d, canvas }))
      setNodes(result.nodes)
      setEdges(result.edges)
      if (selected === blockId) setSelected('ingest')
      setContextMenu(null)
    },
    [nodes, edges, takeSnapshot, historyState, selected, setNodes, setEdges],
  )

  const handlePaletteBlockDrop = useCallback(
    (event) => {
      const blockId = readPipelineBlockDragId(event.dataTransfer)
      if (!blockId) return false
      const container = canvasContainerRef.current
      if (!container) return true
      const bounds = container.getBoundingClientRect()
      const position = {
        x: event.clientX - bounds.left - 60,
        y: event.clientY - bounds.top - 24,
      }
      takeSnapshot(historyState())
      const result = addOptionalBlockToGraph({
        blockId,
        nodes,
        edges,
        rfPosition: position,
        blocks: design?.blocks,
      })
      if (result.error) {
        toast.error(result.error)
        return true
      }
      const canvas = serializePipelineCanvas(result.nodes, result.edges)
      setDesign((d) => {
        const nextBlocks = { ...(d.blocks || {}) }
        if (result.blockPatches) {
          Object.entries(result.blockPatches).forEach(([bid, patch]) => {
            nextBlocks[bid] = { ...(nextBlocks[bid] || {}), ...patch }
          })
        }
        return { ...d, canvas, blocks: nextBlocks }
      })
      setNodes(result.nodes)
      setEdges(result.edges)
      setSelected(blockId)
      setMessage(`Added ${blockId} to the pipeline canvas.`)
      return true
    },
    [nodes, edges, design?.blocks, takeSnapshot, historyState, setNodes, setEdges],
  )

  const tracedEdges = useMemo(() => {
    if (!activeTraceStep) return edges
    const aliases = {
      multi_hop: 'retrieve',
      query_router: 'retrieve',
      elastic_sparse: 'retrieve',
      s3_connector: 'ingest',
      generation: 'generator',
    }
    const blockId = aliases[activeTraceStep] || activeTraceStep
    const edge = edges.find((e) => e.target === blockId)
    if (!edge) return edges
    return edges.map((e) => ({
      ...e,
      animated: e.id === edge.id,
      style: e.id === edge.id ? { stroke: '#10b981', strokeWidth: 2 } : undefined,
    }))
  }, [edges, activeTraceStep])

  if (!projectId) {
    return <p className="text-sm text-slate-600">Select a library from the Libraries tab.</p>
  }

  const messages = (
    <>
      {message && <p className="text-sm text-emerald-800 bg-emerald-50 p-3 rounded-lg">{message}</p>}
      <PostSaveHintBanner hint={postSaveHint} active={active} />
      {error && <p className="text-sm text-red-700 bg-red-50 p-3 rounded-lg">{error}</p>}
    </>
  )

  return (
    <>
    <StudioCanvasShell
      title={displayName || projectId}
      subtitle={COPY.pipelineSettingsHint}
      breadcrumb={
        breadcrumbItems?.length ? (
          <StudioBreadcrumb items={breadcrumbItems} onNavigate={onBreadcrumbNavigate} />
        ) : null
      }
      toolbar={
        <StudioCanvasToolbar
          isDirty={isDirty}
          busy={busy}
          onSave={handleSave}
          onReset={handleReset}
          onFitView={handleFitView}
          onUndo={handleUndo}
          onRedo={handleRedo}
          canUndo={canUndo}
          canRedo={canRedo}
          onExportPng={handleExportPng}
          onExportSvg={handleExportSvg}
          onOpenShortcuts={() => setShortcutsOpen(true)}
          onOpenHistory={() => setHistoryOpen(true)}
        />
      }
      palette={
        <PipelineNodePalette
          selectedBlockId={selected}
          onSelectBlock={setSelected}
          optionalOnCanvas={optionalOnCanvas}
        />
      }
      inspector={
        <PipelineBlockInspector
          selectedBlockId={selected}
          projectId={projectId}
          blocks={blocks}
          overrides={overrides}
          offlineModels={offlineModels}
          design={design}
          setDesign={setDesign}
          updateBlock={updateBlock}
          busy={busy}
          llmConfigured={llmConfigured}
        />
      }
      playground={
        <OperateGeneratePreview
          projectId={projectId}
          generationEnabled={generationEnabled}
          llmConfigured={llmConfigured}
          onStreamDone={handleTraceDone}
          embedded
        />
      }
      messages={messages}
      canvasClassName="h-[320px]"
    >
      <div ref={canvasContainerRef} className="h-full w-full">
        <ReactFlow
          nodes={nodes}
          edges={tracedEdges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          onNodeClick={(_e, n) => setSelected(n.id)}
          onConnect={onConnect}
          isValidConnection={isValidConnection}
          onNodeDragStop={onNodeDragStop}
          onNodeContextMenu={onNodeContextMenu}
          onInit={(inst) => { rfInstanceRef.current = inst }}
          onDragLeave={handleCanvasDragLeave}
          onDragOver={handleCanvasDragOver}
          onDrop={handleCanvasDrop}
          nodeTypes={NODE_TYPES}
          nodesDraggable
          nodesConnectable
          elementsSelectable
          multiSelectionKeyCode="Shift"
          selectionOnDrag
          fitView
        >
          <Background />
          <Controls />
        </ReactFlow>
        <PipelineBlockContextMenu
          open={Boolean(contextMenu)}
          x={contextMenu?.x ?? 0}
          y={contextMenu?.y ?? 0}
          blockId={contextMenu?.blockId}
          label={contextMenu?.label}
          onClose={() => setContextMenu(null)}
          onFocusInspector={(blockId) => setSelected(blockId)}
          onFitView={handleFitBlock}
          onRemove={
            contextMenu?.blockId && isOptionalPipelineBlock(contextMenu.blockId)
              ? () => handleRemoveOptionalBlock(contextMenu.blockId)
              : undefined
          }
        />
      </div>
    </StudioCanvasShell>
    <DesignConflictModal
      open={Boolean(conflict)}
      storedVersion={conflict?.storedVersion}
      expectedVersion={conflict?.expectedVersion ?? serverDesignVersion}
      busy={busy}
      onCancel={() => setConflict(null)}
      onReload={async () => {
        setBusy(true)
        try {
          await refresh()
          setConflict(null)
          setMessage('Reloaded server design.')
        } catch (e) {
          setError(e.message)
        } finally {
          setBusy(false)
        }
      }}
      onOverwrite={async () => {
        setConflict(null)
        await handleSave({ force: true })
      }}
    />
    <DesignHistoryDrawer
      open={historyOpen}
      projectId={projectId}
      busy={busy}
      onClose={() => setHistoryOpen(false)}
      onRestore={handleRestoreSnapshot}
    />
    <CanvasSpotlight
      open={spotlightOpen}
      items={spotlightItems}
      title="Search pipeline blocks"
      placeholder="Jump to ingest, chunk, retrieve…"
      onClose={() => setSpotlightOpen(false)}
      onSelect={handleSpotlightSelect}
    />
    <CanvasShortcutsDialog
      open={shortcutsOpen}
      title="Pipeline canvas shortcuts"
      shortcuts={PIPELINE_SHORTCUTS}
      onClose={() => setShortcutsOpen(false)}
    />
    </>
  )
}

LibraryPipelineCanvas.propTypes = {
  projectId: PropTypes.string,
  displayName: PropTypes.string,
  breadcrumbItems: PropTypes.array,
  onBreadcrumbNavigate: PropTypes.func,
  onDirtyChange: PropTypes.func,
}
