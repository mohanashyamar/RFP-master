import PropTypes from 'prop-types'
import {
  Background,
  MiniMap,
  ReactFlow,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { toast } from 'sonner'
import { StudioCanvasShell } from './studio/StudioCanvasShell'
import { OrgStructureTreeSidebar } from './OrgStructureTreeSidebar'
import { OrgStructureToolbar } from './OrgStructureToolbar'
import { NodeDetailPanel } from './PlatformSidePanels'
import { CanvasSpotlight } from './CanvasSpotlight'
import { CanvasShortcutsDialog } from './CanvasShortcutsDialog'
import { STRUCTURE_SHORTCUTS } from './canvas-shortcuts'
import { StructureNodeContextMenu } from './StructureNodeContextMenu'
import { OrgStructurePalette } from './OrgStructurePalette'
import { AddStructureNodeDialog } from '../AddStructureNodeDialog'
import { DeleteNodeDialog } from '../DeleteNodeDialog'
import { ConfirmModal } from '../../../components/ConfirmModal'
import {
  getStructureMinimapNodeColor,
  STRUCTURE_EDGE_TYPES,
  STRUCTURE_NODE_TYPES,
} from './organization-structure-constants'
import { useOrganizationStructureCanvas } from './useOrganizationStructureCanvas'

const STRUCTURE_HELP_ITEMS = [
  'Draw a connection from parent (right handle) to child (left handle) to place nodes.',
  'Drag a node onto a valid parent to reparent, or use Remove link on a selected edge.',
  'Unplaced nodes use a dashed amber border until connected under org, division, or team.',
  'Canvas positions are saved locally; hierarchy updates when you connect or remove links.',
]

export const OrganizationStructureCanvas = ({
  canvasOrgId,
  structureReadOnly,
  canManageMembers,
  compactChrome,
  structureData,
  chromeRef,
  chromeLayoutKey,
  onTreeSelectReady,
}) => {
  const canvas = useOrganizationStructureCanvas({
    canvasOrgId,
    structureReadOnly,
    compactChrome,
    structureData,
    chromeRef,
    chromeLayoutKey,
    onTreeSelectReady,
  })

  const inspector = canvas.selectedNodeId ? (
    <NodeDetailPanel
      selectedNodeId={canvas.selectedNodeId}
      nodesById={canvas.nodesById}
      organization={canvas.organization}
      mutations={canvas.mutations}
      readOnly={structureReadOnly}
      canEditPermissions={canManageMembers}
      onClose={() => canvas.setSelectedNodeId(null)}
      onDeleteNode={(node) => canvas.setDeleteTarget(node)}
      embedded
    />
  ) : (
    <div className="p-4 text-sm text-slate-500">
      Select a division, team, or collection on the canvas to view details and actions.
    </div>
  )

  return (
  <>
    <div
      className={`${compactChrome ? 'flex flex-col flex-1 min-h-0' : ''}`}
      style={compactChrome ? undefined : { height: canvas.canvasHeight }}
    >
      <StudioCanvasShell
        fillHeight={compactChrome}
        canvasClassName={compactChrome ? 'flex-1 min-h-0 h-full' : 'h-[480px]'}
        subtitle="Divisions, teams, and collections — connect nodes to build your organization hierarchy."
        toolbar={
          <OrgStructureToolbar
            busy={canvas.mutationBusy}
            readOnly={structureReadOnly}
            selectedCount={canvas.selectedNodeIds?.length ?? 0}
            canUndo={canvas.canUndo}
            canRedo={canvas.canRedo}
            onUndo={canvas.handleCanvasUndo}
            onRedo={canvas.handleCanvasRedo}
            onZoomIn={canvas.handleZoomIn}
            onZoomOut={canvas.handleZoomOut}
            onFitView={canvas.handleFitView}
            onAutoLayout={canvas.handleAutoLayout}
            onResetLayout={canvas.handleResetLayout}
            onExportPng={canvas.handleExportPng}
            onExportSvg={canvas.handleExportSvg}
            onOpenShortcuts={() => canvas.setShortcutsOpen(true)}
            onBulkDelete={canvas.handleBulkDeleteClick}
            onOpenHelp={() => canvas.setCanvasHelpOpen(true)}
          />
        }
        palette={
          <OrgStructurePalette
            selectedNodeId={canvas.selectedNodeId}
            nodesById={canvas.nodesById}
            structureRules={canvas.structureRules}
            readOnly={structureReadOnly}
            onAddChild={(parentId, childType) => canvas.setAddDialog({ parentId, childType })}
          />
        }
        sidebar={
          <OrgStructureTreeSidebar
            tree={canvas.tree}
            nodesById={canvas.nodesById}
            selectedNodeId={canvas.selectedNodeId}
            onSelectNode={canvas.handleTreeSelect}
            onMoveNode={canvas.handleTreeMove}
            structureRules={canvas.structureRules}
            mutationBusy={canvas.mutationBusy}
            readOnly={structureReadOnly}
          />
        }
        inspector={inspector}
      >
        <div ref={canvas.canvasAreaRef} className="h-full w-full">
          <svg className="absolute w-0 h-0" aria-hidden>
            <defs>
              <marker id="hierarchy-arrow" markerWidth="8" markerHeight="8" refX="6" refY="3" orient="auto">
                <path d="M0,0 L0,6 L6,3 z" fill="#94a3b8" />
              </marker>
            </defs>
          </svg>
          <ReactFlow
            nodes={canvas.nodes}
            edges={canvas.edges}
            onNodesChange={canvas.onNodesChange}
            onEdgesChange={canvas.onEdgesChange}
            nodeTypes={STRUCTURE_NODE_TYPES}
            edgeTypes={STRUCTURE_EDGE_TYPES}
            onInit={(instance) => {
              canvas.rfInstanceRef.current = instance
              canvas.scheduleStructureFit()
            }}
            onPaneClick={canvas.onPaneClick}
            onSelectionChange={canvas.onSelectionChange}
            onConnect={canvas.onConnect}
            onReconnect={canvas.onReconnect}
            onNodeDrag={canvas.onNodeDrag}
            onNodeDragStart={canvas.onNodeDragStart}
            onNodeDragStop={canvas.onNodeDragStop}
            onNodeContextMenu={canvas.onNodeContextMenu}
            nodesConnectable={!structureReadOnly}
            edgesReconnectable={!structureReadOnly}
            multiSelectionKeyCode="Shift"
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
              nodeColor={getStructureMinimapNodeColor}
              zoomable
              pannable
            />
          </ReactFlow>
          {canvas.onlyOrgRoot && (
            <div
              className="pointer-events-none absolute inset-0 flex items-center justify-center"
              aria-hidden
            >
              <p className="text-sm text-slate-500 bg-white/90 border border-slate-200 rounded-lg px-4 py-2 shadow-sm max-w-xs text-center">
                Use the palette or + buttons on your organization node to add divisions, teams, or collections.
              </p>
            </div>
          )}
          <StructureNodeContextMenu
            open={Boolean(canvas.contextMenu && canvas.contextMenuNode)}
            x={canvas.contextMenu?.x ?? 0}
            y={canvas.contextMenu?.y ?? 0}
            node={canvas.contextMenuNode}
            readOnly={structureReadOnly}
            onClose={() => canvas.setContextMenu(null)}
            onRename={(node) => {
              canvas.setSelectedNodeId(node.id)
              toast.info('Double-click the node label to rename.')
            }}
            onAddChild={(parentId, childType) => canvas.setAddDialog({ parentId, childType })}
            onOpenLibrary={(projectId) => canvas.callbacksRef.current.onOpenLibrary(projectId)}
            onOpenPipeline={(projectId) => canvas.callbacksRef.current.onOpenPipeline(projectId)}
            onDelete={(node) => canvas.setDeleteTarget(node)}
          />
        </div>
      </StudioCanvasShell>
    </div>

    {canvas.canvasHelpOpen && (
      <dialog
        open
        className="fixed inset-0 z-50 m-auto w-full max-w-md rounded-xl border border-slate-200 bg-white p-4 shadow-xl"
        aria-label="Structure canvas help"
        onClose={() => canvas.setCanvasHelpOpen(false)}
      >
        <div className="space-y-3">
          <div className="flex items-center justify-between gap-2">
            <p className="font-semibold text-slate-900">Editing structure</p>
            <button
              type="button"
              className="text-sm text-slate-500 hover:text-slate-800"
              onClick={() => canvas.setCanvasHelpOpen(false)}
            >
              Close
            </button>
          </div>
          <ul className="list-disc pl-4 space-y-1 text-xs text-slate-700">
            {STRUCTURE_HELP_ITEMS.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      </dialog>
    )}

    {canvas.addDialog && (
      <AddStructureNodeDialog
        open
        nodeType={canvas.addDialog.childType}
        onConfirm={canvas.handleAddConfirm}
        onClose={() => canvas.setAddDialog(null)}
      />
    )}
    <DeleteNodeDialog
      open={Boolean(canvas.deleteTarget)}
      node={canvas.deleteTarget}
      childCount={
        canvas.deleteTarget
          ? canvas.flatNodes.filter((n) => n.parent_id === canvas.deleteTarget.id).length
          : 0
      }
      busy={canvas.mutationBusy}
      onClose={() => canvas.setDeleteTarget(null)}
      onConfirm={canvas.handleDeleteConfirm}
    />
    {canvas.confirmDialog && (
      <ConfirmModal
        message={canvas.confirmDialog.message}
        confirmLabel={canvas.confirmDialog.confirmLabel}
        confirmClassName={canvas.confirmDialog.confirmClassName}
        onConfirm={canvas.confirmDialog.onConfirm}
        onCancel={() => canvas.setConfirmDialog(null)}
      />
    )}
    {canvas.bulkDeleteIds?.length > 0 && (
      <ConfirmModal
        message={`Remove ${canvas.bulkDeleteIds.length} selected nodes and their subtrees? This cannot be undone.`}
        confirmLabel="Remove all"
        confirmClassName="bg-red-600 hover:bg-red-700 text-white"
        onConfirm={canvas.handleBulkDeleteConfirm}
        onCancel={canvas.clearBulkDelete}
      />
    )}
    <CanvasSpotlight
      open={canvas.spotlightOpen}
      items={canvas.spotlightItems}
      title="Search organization"
      placeholder="Find division, team, or collection…"
      onClose={() => canvas.setSpotlightOpen(false)}
      onSelect={canvas.handleSpotlightSelect}
    />
    <CanvasShortcutsDialog
      open={canvas.shortcutsOpen}
      title="Structure canvas shortcuts"
      shortcuts={STRUCTURE_SHORTCUTS}
      onClose={() => canvas.setShortcutsOpen(false)}
    />
  </>
  )
}

OrganizationStructureCanvas.propTypes = {
  canvasOrgId: PropTypes.string,
  structureReadOnly: PropTypes.bool,
  canManageMembers: PropTypes.bool,
  compactChrome: PropTypes.bool,
  structureData: PropTypes.object,
  chromeRef: PropTypes.shape({ current: PropTypes.any }),
  chromeLayoutKey: PropTypes.number,
  onTreeSelectReady: PropTypes.func,
}
