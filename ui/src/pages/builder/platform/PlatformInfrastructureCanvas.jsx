import PropTypes from 'prop-types'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ReactFlow,
  Background,
  Controls,
  useNodesState,
  useEdgesState,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { toast } from 'sonner'
import { PostSaveHintBanner } from '../../../components/PostSaveHintBanner'
import { CredentialForm, defaultCredentialForm } from '../../../components/CredentialForm'
import { OrgCloudInferencePanel } from '../../../components/models/OrgCloudInferencePanel'
import { OrgVectorDbPanel } from '../../../components/vector-db/OrgVectorDbPanel'
import { AdminOrgFeaturesPanel } from '../../../components/org/AdminOrgFeaturesPanel'
import { AdminOrgStoragePanel } from '../../../components/org/AdminOrgStoragePanel'
import { VectorBackendSelector } from '../../settings/VectorBackendSelector'
import { useAuth } from '../../../context/AuthContext'
import { isModelReadyForUse } from '../../../studio/model-catalog-api'
import {
  getPlatformDesign,
  resetPlatformDesign,
  savePlatformDesign,
  saveCredential,
  testCredential,
  deleteCredential,
  listCredentials,
} from '../../../studio/builder-api'
import { useCanvasPositions } from '../../../hooks/useCanvasPositions'
import { NAV } from '../../../studio/copy'
import { StudioCanvasShell } from '../canvas/studio/StudioCanvasShell'
import { StudioCanvasToolbar } from '../canvas/studio/StudioCanvasToolbar'
import { useCanvasDirtyState } from '../canvas/studio/useCanvasDirtyState'
import { BlockInspector } from '../BlockInspector'
import { ConfirmModal } from '../../../components/ConfirmModal'
import { DesignConflictModal } from '../DesignConflictModal'
import { isDesignVersionConflict, parseDesignConflict } from '../design-version-conflict'
import { PlatformBlockPalette } from './PlatformBlockPalette'
import { PlatformBlockNode } from './nodes/PlatformBlockNode'
import {
  buildPlatformEdges,
  buildPlatformNodes,
  getPlatformCanvasScope,
  serializePlatformCanvas,
} from './platform-canvas-model'

const NODE_TYPES = { platformBlock: PlatformBlockNode }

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

export function PlatformInfrastructureCanvas({
  orgId,
  design,
  setDesign,
  offlineModels,
  onModelsChanged,
  readOnly = false,
  credentials: credentialsProp,
  onCredentialsChange,
}) {
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [postSaveHint, setPostSaveHint] = useState('')
  const [selected, setSelected] = useState('vector_store')
  const [credentials, setCredentials] = useState(credentialsProp || [])
  const [credForm, setCredForm] = useState(defaultCredentialForm())
  const [confirmDialog, setConfirmDialog] = useState(null)
  const [serverDesignVersion, setServerDesignVersion] = useState(design?.design_version ?? 1)
  const [conflict, setConflict] = useState(null)
  const rfInstanceRef = useRef(null)
  const { isPlatformAdmin } = useAuth()

  useEffect(() => {
    if (design?.design_version != null) {
      setServerDesignVersion(design.design_version)
    }
  }, [design?.design_version])

  const blocks = design?.blocks || {}
  const modelsReady = modelsReadyForSave(offlineModels, blocks)

  const [nodes, setNodes, onNodesChange] = useNodesState([])
  const [edges, setEdges, onEdgesChange] = useEdgesState([])

  const { isDirty, markClean } = useCanvasDirtyState(design)

  const canvasScope = orgId ? getPlatformCanvasScope(orgId) : null
  useCanvasPositions(nodes, canvasScope, design?.design_version)

  useEffect(() => {
    if (credentialsProp) setCredentials(credentialsProp)
  }, [credentialsProp])

  useEffect(() => {
    if (!design || !orgId) return
    setNodes(buildPlatformNodes(design, selected, orgId))
    setEdges(buildPlatformEdges(design.canvas?.edges))
  }, [design, selected, orgId, setNodes, setEdges])

  const refreshCredentials = useCallback(async () => {
    if (readOnly) {
      setCredentials([])
      onCredentialsChange?.([])
      return
    }
    const creds = await listCredentials()
    const list = creds.credentials || []
    setCredentials(list)
    onCredentialsChange?.(list)
  }, [onCredentialsChange, readOnly])

  const handleSave = async (options = {}) => {
    if (readOnly || !orgId || !design) return
    setBusy(true)
    setError('')
    try {
      const canvas = serializePlatformCanvas(nodes, edges)
      const payload = { ...design, canvas }
      const res = await savePlatformDesign(payload, true, orgId, {
        expectedVersion: options.force ? undefined : serverDesignVersion,
        force: options.force,
      })
      if (res.status === 'blocked') {
        const messages = (res.issues || []).map((issue) => issue.message).filter(Boolean).join(' ')
        setError(messages || 'Save blocked by validation issues.')
        toast.error(messages || 'Could not apply organization defaults.')
        return
      }
      const nextVersion = res.designVersion ?? payload.design_version
      setServerDesignVersion(nextVersion)
      setDesign((prev) => ({ ...prev, design_version: nextVersion }))
      setPostSaveHint(res.post_save_hint || 'ready')
      markClean()
      setConflict(null)
      toast.success('Organization defaults saved.')
    } catch (e) {
      if (isDesignVersionConflict(e)) {
        const parsed = parseDesignConflict(e)
        if (parsed) {
          setConflict(parsed)
          setError('')
          return
        }
      }
      const issueMessages = (e.body?.issues || [])
        .map((issue) => issue.message)
        .filter(Boolean)
        .join(' ')
      const message = issueMessages || e.message || 'Save failed.'
      setError(message)
      toast.error(message)
    } finally {
      setBusy(false)
    }
  }

  const handleReset = () => {
    if (readOnly) return
    setConfirmDialog({
      message: 'Reset organization defaults to product defaults?',
      confirmLabel: 'Reset defaults',
      confirmClassName:
        'px-4 py-2 text-sm font-medium text-white bg-amber-600 hover:bg-amber-700 rounded-lg',
      onConfirm: async () => {
        setConfirmDialog(null)
        setBusy(true)
        setError('')
        try {
          const res = await resetPlatformDesign(orgId)
          const plat = await getPlatformDesign(orgId)
          setDesign(plat.design)
          setServerDesignVersion(plat.designVersion ?? plat.design?.design_version ?? 1)
          setPostSaveHint(res.post_save_hint || 'ready')
          toast.success('Reset to defaults.')
        } catch (e) {
          setError(e.message)
        } finally {
          setBusy(false)
        }
      },
    })
  }

  const handleSaveCredential = async () => {
    setBusy(true)
    try {
      await saveCredential(credForm)
      setCredForm(defaultCredentialForm())
      await refreshCredentials()
      toast.success('Credential saved.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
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

  const handleDeleteCredential = (credId) => {
    setConfirmDialog({
      message: 'Delete this credential? Designs referencing it will need a new key.',
      confirmLabel: 'Delete credential',
      onConfirm: async () => {
        setConfirmDialog(null)
        setBusy(true)
        setError('')
        try {
          await deleteCredential(credId)
          await refreshCredentials()
          toast.success('Credential deleted.')
        } catch (e) {
          setError(e.message)
          toast.error(e.message)
        } finally {
          setBusy(false)
        }
      },
    })
  }

  const handleFitView = () => {
    const inst = rfInstanceRef.current
    if (inst) inst.fitView({ padding: 0.3, duration: 200 })
  }

  const updateBlock = (blockId, blockData) => {
    setDesign((prev) => ({
      ...prev,
      blocks: { ...prev?.blocks, [blockId]: blockData },
    }))
  }

  const messages = (
    <>
      <PostSaveHintBanner hint={postSaveHint} active={null} />
      {error && <p className="text-sm text-red-700 bg-red-50 p-3 rounded-lg">{error}</p>}
      {readOnly && (
        <p className="text-xs text-slate-600 bg-slate-50 border border-slate-200 rounded-lg px-3 py-2">
          Organization defaults are read-only for your role. Contact an org admin to change storage,
          models, or credentials.
        </p>
      )}
      {!readOnly && !modelsReady && (
        <p className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2" role="alert">
          No embedding and reranker models are ready yet. Register models in the catalog, download
          weights, and activate them before saving organization defaults.
        </p>
      )}
    </>
  )

  const inspector = (
    <div className="p-3 space-y-4">
      <BlockInspector
        blockId={selected}
        blockData={blocks[selected]}
        onChange={(data) => updateBlock(selected, data)}
        offlineModels={offlineModels}
        disabled={busy || readOnly}
      />
      <OrgCloudInferencePanel
        orgId={orgId}
        readOnly={readOnly}
        busy={busy}
        onChanged={onModelsChanged}
      />
      <div className="border border-slate-200 rounded-lg p-3 space-y-3">
        <h3 className="text-sm font-semibold text-slate-900">Vector database</h3>
        <p className="text-xs text-slate-500">
          Active backend and cloud or BYOD vector credentials for this organization.
        </p>
        <VectorBackendSelector orgId={orgId} />
        <OrgVectorDbPanel orgId={orgId} readOnly={readOnly} busy={busy} />
      </div>
      {isPlatformAdmin && <AdminOrgFeaturesPanel orgId={orgId} />}
      {isPlatformAdmin && <AdminOrgStoragePanel orgId={orgId} />}
      <div className="border border-slate-200 rounded-lg p-3 space-y-3">
        <h3 className="text-sm font-semibold text-slate-900">API credentials</h3>
        <p className="text-xs text-slate-500">Keys are stored server-side; designs reference credentials by ID only.</p>
        <ul className="text-sm text-slate-700 space-y-1">
          {credentials.map((c) => (
            <li key={c.id} className="flex justify-between items-center gap-2 py-0.5">
              <span>{c.label} ({c.provider})</span>
              <span className="flex items-center gap-2">
                <button
                  type="button"
                  disabled={readOnly}
                  className="text-indigo-600 text-xs hover:underline disabled:opacity-50"
                  onClick={() => handleTestCredential(c.id)}
                >
                  Test
                </button>
                <button
                  type="button"
                  disabled={readOnly}
                  className="text-red-600 text-xs hover:underline disabled:opacity-50"
                  onClick={() => handleDeleteCredential(c.id)}
                >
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
          onSubmit={handleSaveCredential}
        />
      </div>
    </div>
  )

  return (
    <>
      <StudioCanvasShell
        title={NAV.orgInfrastructure}
        subtitle="Search database, indexing model, and reranking defaults for all libraries in this organization."
        messages={messages}
        toolbar={
          <StudioCanvasToolbar
            isDirty={isDirty}
            busy={busy}
            onSave={() => handleSave()}
            onReset={handleReset}
            onFitView={handleFitView}
            saveDisabled={!modelsReady}
            saveTitle={
              modelsReady
                ? undefined
                : 'Select active embedding and reranker models before saving'
            }
          />
        }
        palette={
          <PlatformBlockPalette selectedBlockId={selected} onSelectBlock={setSelected} />
        }
        inspector={inspector}
        canvasClassName="h-[320px]"
      >
        <ReactFlow
          nodes={nodes}
          edges={edges}
          onNodesChange={onNodesChange}
          onEdgesChange={onEdgesChange}
          nodeTypes={NODE_TYPES}
          nodesDraggable={!readOnly}
          nodesConnectable={false}
          elementsSelectable
          onInit={(inst) => {
            rfInstanceRef.current = inst
          }}
          onNodeClick={(_, node) => setSelected(node.id)}
          fitView
          proOptions={{ hideAttribution: true }}
        >
          <Background gap={20} color="#e2e8f0" />
          <Controls showInteractive={false} />
        </ReactFlow>
      </StudioCanvasShell>
      {confirmDialog && (
        <ConfirmModal
          message={confirmDialog.message}
          confirmLabel={confirmDialog.confirmLabel}
          confirmClassName={confirmDialog.confirmClassName}
          onConfirm={confirmDialog.onConfirm}
          onCancel={() => setConfirmDialog(null)}
        />
      )}
      <DesignConflictModal
        open={Boolean(conflict)}
        storedVersion={conflict?.storedVersion}
        expectedVersion={conflict?.expectedVersion ?? serverDesignVersion}
        busy={busy}
        onCancel={() => setConflict(null)}
        onReload={async () => {
          if (!orgId) return
          setBusy(true)
          try {
            const plat = await getPlatformDesign(orgId)
            setDesign(plat.design)
            setServerDesignVersion(plat.designVersion ?? plat.design?.design_version ?? 1)
            setConflict(null)
            toast.success('Reloaded server defaults.')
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
    </>
  )
}

PlatformInfrastructureCanvas.propTypes = {
  orgId: PropTypes.string,
  design: PropTypes.object,
  setDesign: PropTypes.func.isRequired,
  offlineModels: PropTypes.object,
  onModelsChanged: PropTypes.func,
  readOnly: PropTypes.bool,
  credentials: PropTypes.array,
  onCredentialsChange: PropTypes.func,
}
