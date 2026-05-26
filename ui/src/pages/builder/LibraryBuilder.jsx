import PropTypes from 'prop-types'
import { useCallback, useEffect, useRef, useState } from 'react'
import {
  ReactFlow,
  Background,
  Controls,
  useNodesState,
  useEdgesState,
  MarkerType,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { useCanvasPositions } from '../../hooks/useCanvasPositions'
import { edgesFromCanvas, getCanvasStorageKey, saveCanvasPositions } from '../../lib/canvas-persistence'
import {
  applyLibrary,
  assignPromptTemplate,
  compileLibraryDesign,
  getLibraryDesign,
  listBuilderModels,
  saveLibraryDesign,
} from '../../studio/builder-api'
import { ConnectPanel } from './connect/ConnectPanel'
import { FILE_GROUPS } from '../../studio/copy'
import { GeneratorPanel } from './generator/GeneratorPanel'
import { LIBRARY_EDGES, libraryNodeStyle, nodesFromLibraryDesign } from './library-canvas'

const VARIANT_MODES = [
  { id: 'minimal', label: 'Minimal (original query only)' },
  { id: 'smart', label: 'Smart (local expansion)' },
  { id: 'full', label: 'Full (templates + expansion)' },
  { id: 'hyde', label: 'HyDE (LLM hypothetical passage)' },
]

const DEFAULT_ALLOWED_EXTENSIONS = FILE_GROUPS.flatMap((g) => g.extensions)

const RETRIEVAL_MODES = [
  { id: 'hybrid', label: 'Hybrid (dense + BM25 + rerank)' },
  { id: 'vector', label: 'Vector only' },
  { id: 'bm25', label: 'BM25 only' },
]

export const LibraryBuilder = ({ projectId, displayName }) => {
  const [design, setDesign] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [selected, setSelected] = useState(null)
  const [offlineModels, setOfflineModels] = useState({ embedding: [], rerank: [] })

  const blocks = design?.blocks || {}
  const overrides = design?.overrides || {}
  const canvasSnapshotRef = useRef('')
  const canvasContainerRef = useRef(null)
  const designVersion = design?.design_version ?? 1
  const canvasScope = projectId ? `library:${projectId}` : null

  const [nodes, setNodes, onNodesChange] = useNodesState([])
  const [edges, setEdges, onEdgesChange] = useEdgesState(
    LIBRARY_EDGES.map((e) => ({
      ...e,
      markerEnd: { type: MarkerType.ArrowClosed },
    })),
  )
  useCanvasPositions(nodes, canvasScope, designVersion)

  const refresh = useCallback(async () => {
    if (!projectId) return
    const [data, embed, rerank] = await Promise.all([
      getLibraryDesign(projectId),
      listBuilderModels('embedding'),
      listBuilderModels('rerank'),
    ])
    setDesign(data.design)
    setOfflineModels({ embedding: embed.models || [], rerank: rerank.models || [] })
  }, [projectId])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  useEffect(() => {
    if (!design || !projectId) return
    const snap = JSON.stringify(design.canvas ?? null)
    if (snap === canvasSnapshotRef.current) return
    canvasSnapshotRef.current = snap
    setNodes(nodesFromLibraryDesign(design, selected, projectId))
    setEdges(edgesFromCanvas(design.canvas?.edges, LIBRARY_EDGES, MarkerType.ArrowClosed))
  }, [design, selected, projectId, setNodes, setEdges])

  useEffect(() => {
    setNodes((nds) =>
      nds.map((n) => ({
        ...n,
        style: libraryNodeStyle(n.id, selected),
      })),
    )
  }, [selected, setNodes])

  const handleSave = async (compile) => {
    if (!projectId) return
    setBusy(true)
    setError('')
    try {
      const payload = {
        ...design,
        project_id: projectId,
        canvas: {
          nodes: nodes.map((n) => ({ id: n.id, type: n.id, position: n.position })),
          edges: edges.map((e) => ({ id: e.id, source: e.source, target: e.target })),
        },
      }
      await saveLibraryDesign(projectId, payload, compile)
      setMessage(compile ? 'Saved, compiled, and manifest updated.' : 'Library design saved.')
      if (canvasScope) {
        saveCanvasPositions(getCanvasStorageKey(canvasScope, designVersion), nodes)
        canvasSnapshotRef.current = JSON.stringify(payload.canvas ?? null)
      }
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleApply = async () => {
    setBusy(true)
    try {
      await applyLibrary(projectId)
      setMessage('Applied to runtime.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleCompile = async () => {
    if (!projectId) return
    setBusy(true)
    setError('')
    try {
      await compileLibraryDesign(projectId)
      setMessage('Library compiled.')
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const updateBlock = (blockId, patch) => {
    setDesign((d) => ({
      ...d,
      blocks: {
        ...d.blocks,
        [blockId]: { ...d.blocks?.[blockId], ...patch },
      },
    }))
  }

  const handleCanvasTemplateDrop = async (event) => {
    event.preventDefault()
    if (!projectId) return
    const templateId =
      event.dataTransfer.getData('application/x-rfp-template-id') || event.dataTransfer.getData('text/plain')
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

  if (!projectId) {
    return <p className="text-sm text-slate-600">Select a library from the Libraries tab.</p>
  }

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap justify-between gap-2">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">{displayName || projectId}</h2>
          <p className="text-sm text-slate-600">Pipeline for this document library.</p>
        </div>
        <div className="flex gap-2">
          <button type="button" disabled={busy} onClick={() => handleSave(false)} className="px-3 py-1.5 text-sm border rounded-lg">Save</button>
          <button type="button" disabled={busy} onClick={() => handleSave(true)} className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg">Save & compile</button>
          <button type="button" disabled={busy} onClick={handleCompile} className="px-3 py-1.5 text-sm border rounded-lg">Compile</button>
          <button type="button" disabled={busy} onClick={handleApply} className="px-3 py-1.5 text-sm bg-slate-800 text-white rounded-lg">Apply</button>
        </div>
      </div>
      {message && <p className="text-sm text-emerald-800 bg-emerald-50 p-3 rounded-lg">{message}</p>}
      {error && <p className="text-sm text-red-700 bg-red-50 p-3 rounded-lg">{error}</p>}
      <div className="grid lg:grid-cols-3 gap-4">
        <div
          ref={canvasContainerRef}
          className="lg:col-span-2 h-[360px] border rounded-xl overflow-hidden bg-white"
        >
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodeClick={(_e, n) => setSelected(n.id)}
            onDragOver={(event) => event.preventDefault()}
            onDrop={handleCanvasTemplateDrop}
            fitView
          >
            <Background />
            <Controls />
          </ReactFlow>
        </div>
        <div className="border rounded-xl p-4 bg-white text-sm space-y-3">
          <h3 className="font-medium text-slate-900">Block settings</h3>
          {selected === 'ingest' && (
            <div className="space-y-3">
              <label className="block">
                <span className="block">Ingest sources</span>
                <input
                  type="text"
                  className="mt-1 w-full border rounded px-2 py-1"
                  value={blocks.ingest?.sources || 'upload,folder'}
                  onChange={(e) => updateBlock('ingest', { sources: e.target.value })}
                />
              </label>
              <label className="flex items-center gap-2">
                <input
                  type="checkbox"
                  checked={Boolean(blocks.ingest?.enrich)}
                  onChange={(e) => updateBlock('ingest', { enrich: e.target.checked })}
                />
                <span>Enrich with AI labels</span>
              </label>
              <p className="text-xs text-slate-500">
                Allowed file extensions at index time (set per library on Operate → Files):{' '}
                {DEFAULT_ALLOWED_EXTENSIONS.map((ext) => `.${ext}`).join(', ')}.
              </p>
            </div>
          )}
          {selected === 'chunk' && (
            <div className="space-y-3">
              <label className="block">
                <span className="block">Chunk tokens</span>
                <input
                  type="number"
                  className="mt-1 w-full border rounded px-2 py-1"
                  value={blocks.chunk?.chunk_tokens ?? 512}
                  onChange={(e) => updateBlock('chunk', { chunk_tokens: Number(e.target.value) })}
                />
              </label>
              <label className="block">
                <span className="block">Chunk overlap</span>
                <input
                  type="number"
                  className="mt-1 w-full border rounded px-2 py-1"
                  value={blocks.chunk?.overlap_tokens ?? 64}
                  onChange={(e) => updateBlock('chunk', { overlap_tokens: Number(e.target.value) })}
                />
              </label>
              <label className="block">
                <span className="block">PDF table mode</span>
                <select
                  className="mt-1 w-full border rounded px-2 py-1"
                  value={blocks.chunk?.pdf_table_mode || 'auto'}
                  onChange={(e) => updateBlock('chunk', { pdf_table_mode: e.target.value })}
                >
                  <option value="auto">auto</option>
                  <option value="markitdown_only">markitdown only</option>
                </select>
              </label>
              <label className="block">
                <span className="block">Tabular anchor column</span>
                <input
                  type="text"
                  className="mt-1 w-full border rounded px-2 py-1"
                  placeholder="e.g. Question ID (blank = first column)"
                  value={blocks.chunk?.anchor_column ?? ''}
                  onChange={(e) => updateBlock('chunk', {
                    anchor_column: e.target.value.trim() || null,
                  })}
                />
              </label>
            </div>
          )}
          {selected === 'retrieve' && (
            <div className="space-y-3">
              <label className="block">
                <span className="block">Retrieval mode</span>
                <select
                  className="mt-1 w-full border rounded px-2 py-1"
                  value={blocks.retrieve?.mode || (blocks.retrieve?.hybrid === false ? 'vector' : 'hybrid')}
                  onChange={(e) => updateBlock('retrieve', { mode: e.target.value, hybrid: e.target.value === 'hybrid' })}
                >
                  {RETRIEVAL_MODES.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </select>
              </label>
              <label className="block">
                <span className="block">Top K</span>
                <input
                  type="number"
                  min="1"
                  max="20"
                  className="mt-1 w-full border rounded px-2 py-1"
                  value={blocks.retrieve?.top_k ?? 8}
                  onChange={(e) => updateBlock('retrieve', { top_k: Number(e.target.value) })}
                />
              </label>
              <label className="block">
                <span className="block">Confidence threshold</span>
                <input
                  type="number"
                  min="0"
                  max="1"
                  step="0.05"
                  className="mt-1 w-full border rounded px-2 py-1"
                  value={blocks.retrieve?.confidence_threshold ?? 0.45}
                  onChange={(e) => updateBlock('retrieve', { confidence_threshold: Number(e.target.value) })}
                />
                <span className="text-xs text-slate-500 mt-1 block">
                  Minimum rerank score for a hit to count as a match (default 0.45).
                </span>
              </label>
              <label className="block">
                <span className="block">Query expansion</span>
                <select
                  className="mt-1 w-full border rounded px-2 py-1"
                  value={blocks.retrieve?.variant_mode || 'smart'}
                  onChange={(e) => updateBlock('retrieve', { variant_mode: e.target.value })}
                >
                  {VARIANT_MODES.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </select>
                {blocks.retrieve?.variant_mode === 'hyde' && (
                  <p className="mt-1 text-xs text-amber-700">HyDE requires an LLM configured in Settings.</p>
                )}
              </label>
            </div>
          )}
          {selected === 'generator' && projectId && (
            <GeneratorPanel projectId={projectId} blocks={blocks} setDesign={setDesign} />
          )}
          {selected === 'connect' && (
            <ConnectPanel
              projectId={projectId}
              connectBlock={blocks.connect || {}}
              disabled={busy}
              onChange={(next) => updateBlock('connect', next)}
            />
          )}
          <h3 className="font-medium text-slate-900 pt-2">Model overrides</h3>
          <label className="block">
            <span className="block">Embedding override</span>
            <select
              className="mt-1 w-full border rounded px-2 py-1"
              value={overrides.embedding?.model_id || ''}
              onChange={(e) =>
                setDesign((d) => ({
                  ...d,
                  overrides: {
                    ...d.overrides,
                    embedding: e.target.value
                      ? { model_id: e.target.value, source: 'offline_catalog' }
                      : null,
                  },
                }))
              }
            >
              <option value="">Inherit platform default</option>
              {offlineModels.embedding.map((m) => (
                <option key={m.id} value={m.id}>{m.label}</option>
              ))}
            </select>
          </label>
          <label className="block">
            <span className="block">Rerank override</span>
            <select
              className="mt-1 w-full border rounded px-2 py-1"
              value={overrides.rerank?.model_id || ''}
              onChange={(e) =>
                setDesign((d) => ({
                  ...d,
                  overrides: {
                    ...d.overrides,
                    rerank: e.target.value
                      ? { model_id: e.target.value, source: 'offline_catalog' }
                      : null,
                  },
                }))
              }
            >
              <option value="">Inherit platform default</option>
              {offlineModels.rerank.map((m) => (
                <option key={m.id} value={m.id}>{m.label}</option>
              ))}
            </select>
          </label>
          {!selected && <p className="text-slate-500">Click a pipeline block to configure it.</p>}
        </div>
      </div>
    </div>
  )
}

LibraryBuilder.propTypes = {
  projectId: PropTypes.string,
  displayName: PropTypes.string,
}
