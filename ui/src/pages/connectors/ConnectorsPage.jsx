import { useEffect, useMemo, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { toast } from 'sonner'
import { PageHeader } from '../../components/PageHeader'
import { useOrg } from '../../context/OrgContext'
import { useLibrary } from '../../context/LibraryContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import {
  createProjectConnector,
  deleteProjectConnector,
  listProjectConnectors,
  listProjectConnectorSyncs,
  syncProjectConnector,
  testProjectConnector,
  updateProjectConnector,
} from '../../studio/connectors-api'
import { ConnectorCard } from './ConnectorCard'
import { ConnectorFormModal } from './ConnectorFormModal'

export default function ConnectorsPage() {
  const { activeOrgId } = useOrg()
  const { activeProjectId: contextProjectId } = useLibrary()
  const { data: structureData } = useWorkspaceStructure(activeOrgId)

  const libraries = useMemo(
    () => (structureData?.structure?.nodes || []).filter((n) => n.project_id),
    [structureData],
  )

  const [projectId, setProjectId] = useState(contextProjectId || '')
  const [modalOpen, setModalOpen] = useState(false)
  const [editingConnector, setEditingConnector] = useState(null)
  const [saving, setSaving] = useState(false)
  const [busyId, setBusyId] = useState('')
  const [runsByConnector, setRunsByConnector] = useState({})

  useEffect(() => {
    if (!projectId && libraries.length > 0) {
      setProjectId(contextProjectId || libraries[0].project_id)
    }
  }, [projectId, contextProjectId, libraries])

  const {
    data: connectorsData,
    isLoading,
    refetch,
  } = useQuery({
    queryKey: ['project-connectors', activeOrgId, projectId],
    queryFn: () => listProjectConnectors(projectId, activeOrgId),
    enabled: Boolean(projectId),
  })

  const connectors = connectorsData?.connectors || []

  const loadSyncRuns = async (connectorId) => {
    if (!projectId) return
    try {
      const res = await listProjectConnectorSyncs(projectId, connectorId, { limit: 20 }, activeOrgId)
      setRunsByConnector((prev) => ({ ...prev, [connectorId]: res?.runs || [] }))
    } catch (err) {
      toast.error(err?.message || 'Failed to load sync history.')
    }
  }

  const handleSave = async (payload) => {
    if (!projectId) return
    setSaving(true)
    try {
      if (editingConnector) {
        await updateProjectConnector(projectId, editingConnector.connector_id, payload, activeOrgId)
        toast.success('Connector updated.')
      } else {
        await createProjectConnector(projectId, payload, activeOrgId)
        toast.success('Connector created.')
      }
      setModalOpen(false)
      setEditingConnector(null)
      await refetch()
    } catch (err) {
      toast.error(err?.message || 'Failed to save connector.')
    } finally {
      setSaving(false)
    }
  }

  const handleTest = async (connector) => {
    setBusyId(connector.connector_id)
    try {
      const res = await testProjectConnector(projectId, connector.connector_id, activeOrgId)
      if (res?.ok) {
        toast.success(res.message || 'Connection succeeded.')
      } else {
        toast.error(res?.message || 'Connection test failed.')
      }
    } catch (err) {
      toast.error(err?.message || 'Connection test failed.')
    } finally {
      setBusyId('')
    }
  }

  const handleSync = async (connector, fullSync) => {
    setBusyId(connector.connector_id)
    try {
      const run = await syncProjectConnector(
        projectId,
        connector.connector_id,
        { fullSync },
        activeOrgId,
      )
      toast.success(
        `Sync ${run.status}: +${run.items_added} added, ${run.items_updated} updated, ${run.items_skipped} skipped, ${run.items_deleted} deleted.`,
      )
      await refetch()
      await loadSyncRuns(connector.connector_id)
    } catch (err) {
      toast.error(err?.message || 'Connector sync failed.')
    } finally {
      setBusyId('')
    }
  }

  const handleDelete = async (connector) => {
    setBusyId(connector.connector_id)
    try {
      await deleteProjectConnector(projectId, connector.connector_id, activeOrgId)
      toast.success(`Deleted connector "${connector.name}".`)
      await refetch()
    } catch (err) {
      toast.error(err?.message || 'Failed to delete connector.')
    } finally {
      setBusyId('')
    }
  }

  return (
    <div className="space-y-6">
      <PageHeader
        title="Data Connectors"
        description="Connect Google Drive, Notion, Slack, GitHub, and websites with incremental sync and source ACL enforcement."
        actions={
          <button
            type="button"
            disabled={!projectId}
            onClick={() => {
              setEditingConnector(null)
              setModalOpen(true)
            }}
            className="rounded-lg bg-indigo-600 px-4 py-2 text-sm font-medium text-white hover:bg-indigo-700 disabled:opacity-50"
          >
            Add connector
          </button>
        }
      />

      <div className="flex flex-wrap items-center gap-3 rounded-xl border border-slate-200 bg-white p-4">
        <label htmlFor="connector-project-select" className="text-xs font-medium text-slate-600">
          Knowledge Library
        </label>
        <select
          id="connector-project-select"
          value={projectId}
          onChange={(e) => setProjectId(e.target.value)}
          className="rounded-lg border border-slate-300 px-3 py-1.5 text-sm"
        >
          {libraries.length === 0 ? (
            <option value="">No libraries available</option>
          ) : (
            libraries.map((lib) => (
              <option key={lib.project_id} value={lib.project_id}>
                {lib.name || lib.project_id}
              </option>
            ))
          )}
        </select>
      </div>

      {isLoading ? (
        <div className="rounded-xl border border-slate-200 bg-white p-8 text-center text-sm text-slate-500">
          Loading connectors…
        </div>
      ) : connectors.length === 0 ? (
        <div className="rounded-xl border border-dashed border-slate-300 bg-white p-10 text-center space-y-2">
          <p className="text-sm font-medium text-slate-800">No connectors configured yet</p>
          <p className="text-xs text-slate-500">
            Add Google Drive, Notion, Slack, GitHub, or a Web Crawler to keep this library synced automatically.
          </p>
        </div>
      ) : (
        <div className="grid gap-4">
          {connectors.map((conn) => (
            <ConnectorCard
              key={conn.connector_id}
              connector={conn}
              busyId={busyId}
              syncRuns={runsByConnector[conn.connector_id]}
              onTest={handleTest}
              onSync={handleSync}
              onToggleHistory={loadSyncRuns}
              onEdit={(item) => {
                setEditingConnector(item)
                setModalOpen(true)
              }}
              onDelete={handleDelete}
            />
          ))}
        </div>
      )}

      <ConnectorFormModal
        open={modalOpen}
        initialConnector={editingConnector}
        saving={saving}
        onClose={() => {
          setModalOpen(false)
          setEditingConnector(null)
        }}
        onSubmit={handleSave}
      />
    </div>
  )
}
