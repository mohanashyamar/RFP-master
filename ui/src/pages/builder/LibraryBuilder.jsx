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
  getLibraryDesign,
  listBuilderModels,
  saveLibraryDesign,
} from '../../studio/builder-api'
import { GeneratorPanel } from './generator/GeneratorPanel'
import { LIBRARY_BLOCKS, LIBRARY_EDGES, libraryNodeStyle, nodesFromLibraryDesign } from './library-canvas'

const VARIANT_MODES = [
  { id: 'minimal', label: 'Minimal (original query only)' },
  { id: 'smart', label: 'Smart (local expansion)' },
  { id: 'full', label: 'Full (templates + expansion)' },
  { id: 'hyde', label: 'HyDE (LLM hypothetical passage)' },
]

export const LibraryBuilder = ({ projectId, displayName }) => {
  const [design, setDesign] = useState(null)
  const [issues, setIssues] = useState([])
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [selected, setSelected] = useState(null)
  const [offlineModels, setOfflineModels] = useState({ embedding: [], rerank: [] })

  const blocks = design?.blocks || {}
  const overrides = design?.overrides || {}
  const canvasSnapshotRef = useRef('')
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
    setIssues(data.issues || [])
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
      const res = await saveLibraryDesign(projectId, payload, compile)
      setIssues(res.issues || [])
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
          <button type="button" disabled={busy} onClick={handleApply} className="px-3 py-1.5 text-sm bg-slate-800 text-white rounded-lg">Apply</button>
        </div>
      </div>
      {message && <p className="text-sm text-emerald-800 bg-emerald-50 p-3 rounded-lg">{message}</p>}
      {error && <p className="text-sm text-red-700 bg-red-50 p-3 rounded-lg">{error}</p>}
      <div className="grid lg:grid-cols-3 gap-4">
        <div className="lg:col-span-2 h-[360px] border rounded-xl overflow-hidden bg-white">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodeClick={(_e, n) => setSelected(n.id)}
            fitView
          >
            <Background />
            <Controls />
          </ReactFlow>
        </div>
        <div className="border rounded-xl p-4 bg-white text-sm space-y-3">
          <h3 className="font-medium text-slate-900">Block settings</h3>
          {selected === 'ingest' && (
            <label className="flex items-center gap-2">
              <input
                type="checkbox"
                checked={Boolean(blocks.ingest?.enrich)}
                onChange={(e) =>
                  setDesign((d) => ({
                    ...d,
                    blocks: { ...d.blocks, ingest: { ...d.blocks.ingest, enrich: e.target.checked } },
                  }))
                }
              />
              Enrich with AI labels
            </label>
          )}
          {selected === 'chunk' && (
            <label className="block">
              Chunk tokens
              <input
                type="number"
                className="mt-1 w-full border rounded px-2 py-1"
                value={blocks.chunk?.chunk_tokens ?? 512}
                onChange={(e) =>
                  setDesign((d) => ({
                    ...d,
                    blocks: {
                      ...d.blocks,
                      chunk: { ...d.blocks.chunk, chunk_tokens: Number(e.target.value) },
                    },
                  }))
                }
              />
            </label>
          )}
          {selected === 'retrieve' && (
            <label className="block">
              Query expansion
              <select
                className="mt-1 w-full border rounded px-2 py-1"
                value={blocks.retrieve?.variant_mode || 'smart'}
                onChange={(e) =>
                  setDesign((d) => ({
                    ...d,
                    blocks: {
                      ...d.blocks,
                      retrieve: { ...d.blocks.retrieve, variant_mode: e.target.value },
                    },
                  }))
                }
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
          )}
          {selected === 'generator' && projectId && (
            <GeneratorPanel projectId={projectId} blocks={blocks} setDesign={setDesign} />
          )}
          <h3 className="font-medium text-slate-900 pt-2">Model overrides</h3>
          <label className="block">
            Embedding override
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
            Rerank override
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
