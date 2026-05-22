import { useCallback, useEffect, useMemo, useRef, useState } from 'react'
import {
  ReactFlow,
  Background,
  Controls,
  MiniMap,
  useNodesState,
  useEdgesState,
  MarkerType,
} from '@xyflow/react'
import '@xyflow/react/dist/style.css'
import { BlockInspector } from './BlockInspector'
import { useCanvasPositions } from '../../hooks/useCanvasPositions'
import {
  edgesFromCanvas,
  getCanvasStorageKey,
  resolveNodePositions,
  saveCanvasPositions,
} from '../../lib/canvas-persistence'
import {
  applyDesignTemplate,
  compilePlatformDesign,
  getPlatformDesign,
  listBuilderModels,
  listDesignTemplates,
  listCredentials,
  saveCredential,
  savePlatformDesign,
  testCredential,
} from '../../studio/builder-api'

const PLATFORM_BLOCKS = [
  { id: 'vector_store', label: 'Search database', x: 80, y: 40 },
  { id: 'structure', label: 'Organization', x: 320, y: 40 },
  { id: 'embedding_default', label: 'Indexing model', x: 80, y: 200 },
  { id: 'rerank_default', label: 'Reranking model', x: 320, y: 200 },
  { id: 'credentials', label: 'Credentials', x: 200, y: 340 },
]

const DEFAULT_EDGES = [
  { id: 'e-vs-emb', source: 'vector_store', target: 'embedding_default' },
  { id: 'e-emb-rr', source: 'embedding_default', target: 'rerank_default' },
]

const blockNodeStyle = (blockId, blocks, selected) => ({
  border: selected === blockId ? '2px solid #4f46e5' : '1px solid #cbd5e1',
  borderRadius: 8,
  padding: 10,
  fontSize: 12,
  background: blocks[blockId] ? '#eef2ff' : '#fff',
  minWidth: 140,
})

const blockNode = (block, blocks, selected, position) => ({
  id: block.id,
  type: 'default',
  position: position || { x: block.x, y: block.y },
  data: { label: block.label },
  style: blockNodeStyle(block.id, blocks, selected),
})

const nodesFromDesign = (design, blocks, selectedBlock) => {
  const version = design?.design_version ?? 1
  const storageKey = getCanvasStorageKey('platform', version)
  const positions = resolveNodePositions(PLATFORM_BLOCKS, design?.canvas?.nodes, storageKey)
  return PLATFORM_BLOCKS.map((b) => blockNode(b, blocks, selectedBlock, positions.get(b.id)))
}

export const PlatformBuilder = () => {
  const [design, setDesign] = useState(null)
  const [issues, setIssues] = useState([])
  const [selectedBlock, setSelectedBlock] = useState(null)
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [message, setMessage] = useState('')
  const [offlineModels, setOfflineModels] = useState({ embedding: [], rerank: [] })
  const [credentials, setCredentials] = useState([])
  const [credForm, setCredForm] = useState({ label: '', provider: 'openai', api_key: '', base_url: 'https://api.openai.com' })
  const [templates, setTemplates] = useState([])
  const canvasSnapshotRef = useRef('')

  const blocks = design?.blocks || {}

  const initialEdges = useMemo(
    () =>
      DEFAULT_EDGES.map((e) => ({
        id: e.id,
        source: e.source,
        target: e.target,
        markerEnd: { type: MarkerType.ArrowClosed },
      })),
    [],
  )

  const [nodes, setNodes, onNodesChange] = useNodesState([])
  const [edges, setEdges, onEdgesChange] = useEdgesState(initialEdges)
  const designVersion = design?.design_version ?? 1
  useCanvasPositions(nodes, 'platform', designVersion)

  const refresh = useCallback(async () => {
    const [data, embed, rerank, creds, tpl] = await Promise.all([
      getPlatformDesign(),
      listBuilderModels('embedding'),
      listBuilderModels('rerank'),
      listCredentials(),
      listDesignTemplates(),
    ])
    setTemplates(tpl.templates || [])
    setDesign(data.design)
    setIssues(data.issues || [])
    setOfflineModels({ embedding: embed.models || [], rerank: rerank.models || [] })
    setCredentials(creds.credentials || [])
  }, [])

  useEffect(() => {
    refresh().catch((e) => setError(e.message))
  }, [refresh])

  useEffect(() => {
    if (!design) return
    const snap = JSON.stringify(design.canvas ?? null)
    if (snap === canvasSnapshotRef.current) return
    canvasSnapshotRef.current = snap
    setNodes(nodesFromDesign(design, blocks, selectedBlock))
    setEdges(edgesFromCanvas(design.canvas?.edges, DEFAULT_EDGES, MarkerType.ArrowClosed))
  }, [design, blocks, selectedBlock, setNodes, setEdges])

  useEffect(() => {
    setNodes((nds) =>
      nds.map((n) => ({
        ...n,
        style: blockNodeStyle(n.id, blocks, selectedBlock),
      })),
    )
  }, [blocks, selectedBlock, setNodes])

  const handleBlockDataChange = (blockId, data) => {
    setDesign((prev) => ({
      ...prev,
      blocks: { ...(prev?.blocks || {}), [blockId]: data },
    }))
  }

  const handleSave = async (compile = false) => {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      const payload = {
        ...design,
        canvas: {
          nodes: nodes.map((n) => ({ id: n.id, type: n.id, position: n.position, data: n.data })),
          edges: edges.map((e) => ({ id: e.id, source: e.source, target: e.target })),
        },
      }
      const res = await savePlatformDesign(payload, compile)
      setIssues(res.issues || [])
      setMessage(compile ? 'Saved and compiled to workspace + libraries.' : 'Design saved.')
      saveCanvasPositions(getCanvasStorageKey('platform', designVersion), nodes)
      canvasSnapshotRef.current = JSON.stringify(payload.canvas ?? null)
      if (res.compile) await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleCompile = async () => {
    setBusy(true)
    setError('')
    try {
      const res = await compilePlatformDesign()
      setMessage(`Compiled ${(res.libraries_compiled || []).length} libraries.`)
      setIssues(res.issues || [])
      await refresh()
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const handleSaveCredential = async () => {
    setBusy(true)
    setError('')
    try {
      await saveCredential(credForm)
      setCredForm({ label: '', provider: 'openai', api_key: '', base_url: 'https://api.openai.com' })
      const creds = await listCredentials()
      setCredentials(creds.credentials || [])
      setMessage('Credential saved.')
    } catch (e) {
      setError(e.message)
    } finally {
      setBusy(false)
    }
  }

  const onNodeClick = useCallback((_evt, node) => {
    setSelectedBlock(node.id)
  }, [])

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-2 items-center justify-between">
        <div>
          <h2 className="text-lg font-semibold text-slate-900">Platform builder</h2>
          <p className="text-sm text-slate-600">Database, organization, and default models for all libraries.</p>
        </div>
        <div className="flex gap-2">
          <button
            type="button"
            disabled={busy}
            onClick={() => handleSave(false)}
            className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg hover:bg-slate-50 disabled:opacity-50"
          >
            Save
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={() => handleSave(true)}
            className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg hover:bg-indigo-700 disabled:opacity-50"
          >
            Save & compile
          </button>
          <button
            type="button"
            disabled={busy}
            onClick={handleCompile}
            className="px-3 py-1.5 text-sm bg-slate-800 text-white rounded-lg hover:bg-slate-900 disabled:opacity-50"
          >
            Compile
          </button>
        </div>
      </div>
      {templates.length > 0 && (
        <div className="flex flex-wrap gap-2 items-center">
          <span className="text-xs text-slate-500">Templates:</span>
          {templates.map((t) => (
            <button
              key={t.id}
              type="button"
              disabled={busy}
              className="px-2 py-1 text-xs border border-slate-300 rounded-lg hover:bg-white"
              onClick={async () => {
                setBusy(true)
                try {
                  await applyDesignTemplate(t.id)
                  setMessage(`Applied template: ${t.label}`)
                  await refresh()
                } catch (e) {
                  setError(e.message)
                } finally {
                  setBusy(false)
                }
              }}
            >
              {t.label}
            </button>
          ))}
        </div>
      )}
      {message && <p className="text-sm text-emerald-800 bg-emerald-50 border border-emerald-200 rounded-lg p-3">{message}</p>}
      {error && <p className="text-sm text-red-700 bg-red-50 border border-red-200 rounded-lg p-3">{error}</p>}
      {issues.length > 0 && (
        <ul className="space-y-1">
          {issues.map((issue) => (
            <li
              key={`${issue.code}-${issue.message}`}
              className={`text-sm rounded-lg px-3 py-2 ${
                issue.severity === 'block' ? 'bg-red-50 text-red-900' : 'bg-amber-50 text-amber-900'
              }`}
            >
              {issue.message}
            </li>
          ))}
        </ul>
      )}
      <div className="grid gap-4 lg:grid-cols-3">
        <div className="lg:col-span-2 h-[420px] border border-slate-200 rounded-xl overflow-hidden bg-white">
          <ReactFlow
            nodes={nodes}
            edges={edges}
            onNodesChange={onNodesChange}
            onEdgesChange={onEdgesChange}
            onNodeClick={onNodeClick}
            fitView
          >
            <Background />
            <Controls />
            <MiniMap />
          </ReactFlow>
        </div>
        <div className="border border-slate-200 rounded-xl bg-white min-h-[200px]">
          <BlockInspector
            blockId={selectedBlock}
            blockData={selectedBlock ? blocks[selectedBlock] : null}
            onChange={(data) => handleBlockDataChange(selectedBlock, data)}
            offlineModels={offlineModels}
            disabled={busy}
          />
        </div>
      </div>
      <section className="border border-slate-200 rounded-xl p-4 bg-white space-y-3">
        <h3 className="text-sm font-semibold text-slate-900">API credentials</h3>
        <p className="text-xs text-slate-500">Keys are stored server-side; designs reference credentials by id only.</p>
        <ul className="text-sm text-slate-700">
          {credentials.map((c) => (
            <li key={c.id} className="flex justify-between gap-2 py-1">
              <span>{c.label} ({c.provider})</span>
              <button
                type="button"
                className="text-indigo-600 text-xs hover:underline"
                onClick={async () => {
                  const r = await testCredential(c.id)
                  setMessage(r.ok ? `Connection OK (${r.model_count} models)` : `Failed: ${r.error}`)
                }}
              >
                Test
              </button>
            </li>
          ))}
        </ul>
        <div className="grid gap-2 sm:grid-cols-2">
          <input
            placeholder="Label"
            className="border border-slate-300 rounded-lg px-2 py-1.5 text-sm"
            value={credForm.label}
            onChange={(e) => setCredForm((f) => ({ ...f, label: e.target.value }))}
          />
          <input
            placeholder="API key"
            type="password"
            className="border border-slate-300 rounded-lg px-2 py-1.5 text-sm"
            value={credForm.api_key}
            onChange={(e) => setCredForm((f) => ({ ...f, api_key: e.target.value }))}
          />
          <input
            placeholder="Base URL"
            className="border border-slate-300 rounded-lg px-2 py-1.5 text-sm sm:col-span-2"
            value={credForm.base_url}
            onChange={(e) => setCredForm((f) => ({ ...f, base_url: e.target.value }))}
          />
        </div>
        <button
          type="button"
          disabled={busy}
          onClick={handleSaveCredential}
          className="px-3 py-1.5 text-sm bg-indigo-600 text-white rounded-lg disabled:opacity-50"
        >
          Add credential
        </button>
      </section>
    </div>
  )
}
