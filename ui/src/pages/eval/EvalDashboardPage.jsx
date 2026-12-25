import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { toast } from 'sonner'
import { PageHeader } from '../../components/PageHeader'
import { useOrg } from '../../context/OrgContext'
import { useLibrary } from '../../context/LibraryContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import {
  addEvalDatasetItems,
  createEvalDataset,
  deleteEvalDataset,
  deleteEvalDatasetItem,
  getEvalDataset,
  getEvalRun,
  listEvalDatasets,
  listEvalRuns,
  triggerEvalRun,
} from '../../studio/eval-api'
import { EvalDatasetEditor } from './EvalDatasetEditor'
import { EvalRunSummary } from './EvalRunSummary'

export default function EvalDashboardPage() {
  const { activeOrgId } = useOrg()
  const { activeProjectId: contextProjectId } = useLibrary()
  const { data: structureData } = useWorkspaceStructure(activeOrgId)

  const libraries = useMemo(
    () => (structureData?.structure?.nodes || []).filter((n) => n.project_id),
    [structureData],
  )

  const [projectId, setProjectId] = useState(contextProjectId || '')
  const [selectedDatasetId, setSelectedDatasetId] = useState('')
  const [selectedRunId, setSelectedRunId] = useState('')
  const [newName, setNewName] = useState('')
  const [newDesc, setNewDesc] = useState('')
  const [topK, setTopK] = useState(5)
  const [minRecall, setMinRecall] = useState(0.5)
  const [minFaithfulness, setMinFaithfulness] = useState(0.6)
  const [busy, setBusy] = useState(false)
  const [running, setRunning] = useState(false)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!projectId && libraries.length > 0) {
      setProjectId(contextProjectId || libraries[0].project_id)
    }
  }, [projectId, contextProjectId, libraries])

  const {
    data: datasetsData,
    refetch: refetchDatasets,
  } = useQuery({
    queryKey: ['eval-datasets', activeOrgId, projectId],
    queryFn: () => listEvalDatasets(projectId, activeOrgId),
    enabled: Boolean(projectId),
  })

  const datasets = datasetsData?.datasets || []

  useEffect(() => {
    if (!datasets.length) {
      setSelectedDatasetId('')
      return
    }
    if (!selectedDatasetId || !datasets.some((d) => d.dataset_id === selectedDatasetId)) {
      setSelectedDatasetId(datasets[0].dataset_id)
    }
  }, [datasets, selectedDatasetId])

  const {
    data: activeDataset,
    refetch: refetchDatasetDetail,
  } = useQuery({
    queryKey: ['eval-dataset-detail', activeOrgId, projectId, selectedDatasetId],
    queryFn: () => getEvalDataset(projectId, selectedDatasetId, activeOrgId),
    enabled: Boolean(projectId && selectedDatasetId),
  })

  const {
    data: runsData,
    refetch: refetchRuns,
  } = useQuery({
    queryKey: ['eval-runs', activeOrgId, projectId, selectedDatasetId],
    queryFn: () => listEvalRuns(projectId, { datasetId: selectedDatasetId || undefined }, activeOrgId),
    enabled: Boolean(projectId),
  })

  const runs = runsData?.runs || []

  useEffect(() => {
    if (!runs.length) {
      setSelectedRunId('')
      return
    }
    if (!selectedRunId || !runs.some((r) => r.run_id === selectedRunId)) {
      setSelectedRunId(runs[0].run_id)
    }
  }, [runs, selectedRunId])

  const { data: activeRun } = useQuery({
    queryKey: ['eval-run-detail', activeOrgId, projectId, selectedRunId],
    queryFn: () => getEvalRun(projectId, selectedRunId, activeOrgId),
    enabled: Boolean(projectId && selectedRunId),
  })

  const handleCreateDataset = async (e) => {
    e.preventDefault()
    if (!projectId || !newName.trim()) return
    setBusy(true)
    setError('')
    try {
      const created = await createEvalDataset(
        projectId,
        { name: newName.trim(), description: newDesc.trim() },
        activeOrgId,
      )
      setNewName('')
      setNewDesc('')
      await refetchDatasets()
      setSelectedDatasetId(created.dataset_id)
      toast.success('Golden dataset created')
    } catch (err) {
      setError(err.message)
      toast.error(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDeleteDataset = async (datasetId) => {
    if (!projectId) return
    setBusy(true)
    setError('')
    try {
      await deleteEvalDataset(projectId, datasetId, activeOrgId)
      await refetchDatasets()
      await refetchRuns()
      toast.success('Dataset deleted')
    } catch (err) {
      setError(err.message)
      toast.error(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleAddItems = async (items) => {
    if (!projectId || !selectedDatasetId) return
    setBusy(true)
    setError('')
    try {
      await addEvalDatasetItems(projectId, selectedDatasetId, items, activeOrgId)
      await Promise.all([refetchDatasetDetail(), refetchDatasets()])
      toast.success(`Added ${items.length} test case(s)`)
    } catch (err) {
      setError(err.message)
      toast.error(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleDeleteItem = async (itemId) => {
    if (!projectId || !selectedDatasetId) return
    setBusy(true)
    setError('')
    try {
      await deleteEvalDatasetItem(projectId, selectedDatasetId, itemId, activeOrgId)
      await Promise.all([refetchDatasetDetail(), refetchDatasets()])
    } catch (err) {
      setError(err.message)
      toast.error(err.message)
    } finally {
      setBusy(false)
    }
  }

  const handleRunEvaluation = async () => {
    if (!projectId || !selectedDatasetId) return
    setRunning(true)
    setError('')
    try {
      const run = await triggerEvalRun(
        projectId,
        selectedDatasetId,
        {
          top_k: topK,
          synthesize_answers: true,
          min_recall: minRecall,
          min_faithfulness: minFaithfulness,
        },
        activeOrgId,
      )
      await refetchRuns()
      setSelectedRunId(run.run_id)
      toast.success('Evaluation run completed')
    } catch (err) {
      setError(err.message)
      toast.error(err.message)
    } finally {
      setRunning(false)
    }
  }

  return (
    <div className="space-y-5">
      <PageHeader
        title="Evaluations"
        description="Manage golden Q&A datasets, run retrieval and faithfulness regressions, and track quality over time."
      />

      {error ? (
        <p className="rounded-lg border border-rose-200 bg-rose-50 p-3 text-sm text-rose-700" role="alert">
          {error}
        </p>
      ) : null}

      <div className="grid gap-4 lg:grid-cols-3">
        <div className="rounded-xl border border-slate-200 bg-white p-4 space-y-4">
          <label className="block text-xs font-medium text-slate-700">
            Library
            <select
              value={projectId}
              onChange={(e) => {
                setProjectId(e.target.value)
                setSelectedDatasetId('')
                setSelectedRunId('')
              }}
              aria-label="Evaluation library"
              className="mt-1 block w-full rounded-lg border border-slate-300 px-3 py-2 text-sm"
            >
              <option value="">— Select library —</option>
              {libraries.map((lib) => (
                <option key={lib.project_id} value={lib.project_id}>
                  {lib.display_name || lib.project_id}
                </option>
              ))}
            </select>
          </label>

          <form onSubmit={handleCreateDataset} className="space-y-2 border-t border-slate-100 pt-3">
            <p className="text-xs font-semibold text-slate-700">New golden dataset</p>
            <input
              type="text"
              value={newName}
              onChange={(e) => setNewName(e.target.value)}
              placeholder="Dataset name (e.g. Security FAQ v1)"
              aria-label="Dataset name"
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            />
            <input
              type="text"
              value={newDesc}
              onChange={(e) => setNewDesc(e.target.value)}
              placeholder="Description (optional)"
              aria-label="Dataset description"
              className="w-full rounded-lg border border-slate-300 px-3 py-1.5 text-xs"
            />
            <button
              type="submit"
              disabled={busy || !projectId || !newName.trim()}
              className="w-full rounded-lg bg-indigo-600 px-3 py-1.5 text-xs font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
            >
              Create dataset
            </button>
          </form>

          <div className="space-y-1.5 border-t border-slate-100 pt-3">
            <p className="text-xs font-semibold text-slate-700">Datasets ({datasets.length})</p>
            {datasets.length === 0 ? (
              <p className="text-xs text-slate-500">No datasets for this library yet.</p>
            ) : (
              <ul className="space-y-1">
                {datasets.map((ds) => {
                  const active = ds.dataset_id === selectedDatasetId
                  return (
                    <li
                      key={ds.dataset_id}
                      className={`flex items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-xs ${
                        active ? 'bg-indigo-50 text-indigo-900 font-medium' : 'hover:bg-slate-50 text-slate-700'
                      }`}
                    >
                      <button
                        type="button"
                        onClick={() => setSelectedDatasetId(ds.dataset_id)}
                        className="min-w-0 flex-1 text-left truncate"
                      >
                        {ds.name} ({ds.item_count})
                      </button>
                      <button
                        type="button"
                        disabled={busy}
                        onClick={() => handleDeleteDataset(ds.dataset_id)}
                        className="text-[11px] text-rose-600 hover:underline"
                      >
                        Delete
                      </button>
                    </li>
                  )
                })}
              </ul>
            )}
          </div>
        </div>

        <div className="lg:col-span-2 space-y-4">
          {activeDataset ? (
            <div className="flex flex-wrap items-end justify-between gap-3 rounded-xl border border-slate-200 bg-white p-4">
              <div className="flex flex-wrap items-end gap-3">
                <label className="text-xs text-slate-600">
                  <span className="block mb-1">Top K</span>
                  <input
                    type="number"
                    min={1}
                    max={20}
                    value={topK}
                    onChange={(e) => setTopK(Number(e.target.value) || 5)}
                    className="w-16 rounded-lg border border-slate-300 px-2 py-1.5 text-xs"
                  />
                </label>
                <label className="text-xs text-slate-600">
                  <span className="block mb-1">Min recall</span>
                  <input
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={minRecall}
                    onChange={(e) => setMinRecall(Number(e.target.value))}
                    className="w-20 rounded-lg border border-slate-300 px-2 py-1.5 text-xs"
                  />
                </label>
                <label className="text-xs text-slate-600">
                  <span className="block mb-1">Min faithfulness</span>
                  <input
                    type="number"
                    min={0}
                    max={1}
                    step={0.05}
                    value={minFaithfulness}
                    onChange={(e) => setMinFaithfulness(Number(e.target.value))}
                    className="w-20 rounded-lg border border-slate-300 px-2 py-1.5 text-xs"
                  />
                </label>
              </div>
              <button
                type="button"
                disabled={running || !activeDataset.items?.length}
                onClick={handleRunEvaluation}
                className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
              >
                {running ? 'Running evaluation…' : 'Run evaluation'}
              </button>
            </div>
          ) : null}

          <EvalDatasetEditor
            dataset={activeDataset}
            busy={busy || running}
            onAddItems={handleAddItems}
            onDeleteItem={handleDeleteItem}
          />

          {runs.length > 1 ? (
            <div className="flex items-center gap-2 text-xs text-slate-600">
              <span className="font-medium">Inspect run:</span>
              <select
                value={selectedRunId}
                onChange={(e) => setSelectedRunId(e.target.value)}
                aria-label="Select evaluation run"
                className="rounded-lg border border-slate-300 bg-white px-2.5 py-1.5 text-xs"
              >
                {runs.map((r) => (
                  <option key={r.run_id} value={r.run_id}>
                    {r.run_id} — Recall {Math.round((r.metrics?.recall_at_k || 0) * 100)}% · Faithfulness {Math.round((r.metrics?.faithfulness_score || 0) * 100)}%
                  </option>
                ))}
              </select>
            </div>
          ) : null}

          <EvalRunSummary run={activeRun} />
        </div>
      </div>
    </div>
  )
}
