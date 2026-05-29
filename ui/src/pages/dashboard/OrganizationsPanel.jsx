import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { ProjectStatusBadge } from '../../components/ProjectStatusBadge'
import { TENANT_ROUTES } from '../../components/navigation/nav-routes'
import { useOrg } from '../../context/OrgContext'
import { OrgConnectionDetails } from './OrgConnectionDetails'
import { OrgStructureSummary } from './OrgStructureSummary'
import {
  createOrganization,
  deleteOrganizationApi,
  loadCursorMcpConfig,
  migrateOrgLegacyIndex,
  retagOrganization,
  startOrganization,
  stopOrganization,
  syncOrgProjects,
  updateOrganizationApi,
} from '../../studio/org-api'

function orgWarmLabel(org, running) {
  if (org.warm_mode === 'full') return 'running'
  if (org.warm_mode === 'partial') return 'partial'
  if (running) return 'running'
  return 'stopped'
}

export const OrganizationsPanel = () => {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const {
    organizations,
    activeOrgId,
    runningOrgIds,
    setActiveOrgId,
    refetchOrganizations,
    isLoading: orgsLoading,
  } = useOrg()
  const [busyOrg, setBusyOrg] = useState('')
  const [newOrgName, setNewOrgName] = useState('')
  const [connectionOrgId, setConnectionOrgId] = useState(null)
  const [copyingMcpAll, setCopyingMcpAll] = useState(false)

  const activeOrg = organizations.find((o) => o.id === activeOrgId)
  const runningSet = new Set(runningOrgIds)

  const handleOpenOrg = async (orgId) => {
    setBusyOrg(orgId)
    try {
      await setActiveOrgId(orgId)
      navigate(TENANT_ROUTES.organizationStructure)
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusyOrg('')
    }
  }

  const handleStartOrg = async (orgId) => {
    setBusyOrg(orgId)
    try {
      await setActiveOrgId(orgId)
      await startOrganization(orgId)
      await refetchOrganizations()
      queryClient.invalidateQueries({ queryKey: ['workspace', 'structure'] })
      queryClient.invalidateQueries({ queryKey: ['projects-list'] })
      toast.success('Organization started')
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusyOrg('')
    }
  }

  const handleStopOrg = async (orgId) => {
    setBusyOrg(orgId)
    try {
      await stopOrganization(orgId)
      await refetchOrganizations()
      queryClient.invalidateQueries({ queryKey: ['projects-list'] })
      toast.success('Organization stopped')
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusyOrg('')
    }
  }

  const handleCreateOrg = async () => {
    const name = newOrgName.trim()
    if (!name) return
    setBusyOrg('create')
    try {
      const res = await createOrganization({ display_name: name })
      setNewOrgName('')
      await refetchOrganizations()
      if (res.organization?.id) {
        await setActiveOrgId(res.organization.id)
        navigate(TENANT_ROUTES.organizationStructure)
      }
      toast.success('Organization created')
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusyOrg('')
    }
  }

  const handleDeleteOrg = async (orgId) => {
    if (!globalThis.confirm(`Delete organization "${orgId}"? This cannot be undone.`)) return
    setBusyOrg(orgId)
    try {
      await deleteOrganizationApi(orgId)
      await refetchOrganizations()
      queryClient.invalidateQueries({ queryKey: ['workspace', 'structure'] })
      toast.success('Organization deleted')
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusyOrg('')
    }
  }

  const handleRenameOrg = async (orgId, displayName) => {
    const name = globalThis.prompt('Organization display name', displayName)?.trim()
    if (!name) return
    setBusyOrg(orgId)
    try {
      await updateOrganizationApi(orgId, { display_name: name })
      await refetchOrganizations()
      toast.success('Organization renamed')
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusyOrg('')
    }
  }

  const handleMigrateLegacy = async () => {
    if (!activeOrgId) return
    setBusyOrg('migrate')
    try {
      const res = await migrateOrgLegacyIndex(activeOrgId)
      toast.success(`Migrated ${res.migrated ?? 0} chunks (${res.skipped ?? 0} skipped)`)
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusyOrg('')
    }
  }

  const handleRetag = async () => {
    if (!activeOrgId) return
    setBusyOrg('retag')
    try {
      const res = await retagOrganization(activeOrgId)
      toast.success(`Updated ${res.chunks_updated ?? 0} chunk metadata rows`)
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusyOrg('')
    }
  }

  const handleCopyCursorMcpAll = async () => {
    setCopyingMcpAll(true)
    try {
      const config = await loadCursorMcpConfig(organizations)
      const text = JSON.stringify(config, null, 2)
      await globalThis.navigator.clipboard.writeText(text)
      toast.success(
        'Copied MCP JSON for all organizations. Merge into ~/.cursor/mcp.json (keep other servers).',
      )
    } catch (err) {
      toast.error(err.message || 'Could not copy MCP config')
    } finally {
      setCopyingMcpAll(false)
    }
  }

  const handleSync = async () => {
    if (!activeOrgId) return
    setBusyOrg('sync')
    try {
      await syncOrgProjects(activeOrgId)
      queryClient.invalidateQueries({ queryKey: ['workspace', 'structure', activeOrgId] })
      toast.success('Unlinked libraries attached to organization')
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusyOrg('')
    }
  }

  if (orgsLoading && !organizations.length) {
    return <p className="text-sm text-slate-500">Loading organizations…</p>
  }

  return (
    <div className="space-y-4">
      <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Organizations</p>
          <div className="flex flex-wrap gap-2 items-center">
            <button
              type="button"
              disabled={copyingMcpAll || !organizations.length}
              onClick={handleCopyCursorMcpAll}
              className="text-xs px-2 py-1 border border-slate-200 rounded-md text-slate-700 hover:bg-slate-50 disabled:opacity-50"
            >
              {copyingMcpAll ? 'Copying…' : 'Copy Cursor MCP (all orgs)'}
            </button>
            <input
              type="text"
              value={newOrgName}
              onChange={(e) => setNewOrgName(e.target.value)}
              placeholder="New organization name"
              className="text-sm border border-slate-200 rounded-md px-2 py-1"
              aria-label="New organization name"
            />
            <button
              type="button"
              disabled={busyOrg === 'create' || !newOrgName.trim()}
              onClick={handleCreateOrg}
              className="text-xs px-2 py-1 bg-indigo-600 text-white rounded-md disabled:opacity-50"
            >
              Add org
            </button>
          </div>
        </div>
        <ul className="space-y-2">
          {organizations.map((org) => {
            const running = runningSet.has(org.id) || (org.warmed_count ?? 0) > 0
            const warmLabel = orgWarmLabel(org, running)
            const isActive = org.id === activeOrgId
            return (
              <li
                key={org.id}
                className={`flex flex-wrap items-center gap-2 text-sm border rounded-lg px-3 py-2 ${
                  isActive ? 'border-indigo-300 bg-indigo-50/40' : 'border-slate-100'
                }`}
              >
                <span className="font-medium text-slate-800">{org.display_name}</span>
                <ProjectStatusBadge status={warmLabel === 'partial' ? 'stopped' : warmLabel} />
                {warmLabel === 'partial' && (
                  <span className="text-xs text-amber-700 font-medium">partial warm</span>
                )}
                {org.cache_warning && (
                  <span className="text-xs text-amber-700">cache limit</span>
                )}
                <span className="text-xs text-slate-400">
                  {org.warmed_count ?? 0}/{org.total_collections ?? 0} libraries warm
                  {typeof org.chunk_count === 'number' && (
                    <> · {org.chunk_count.toLocaleString()} chunks</>
                  )}
                </span>
                <div className="ml-auto flex gap-1">
                  <button
                    type="button"
                    disabled={busyOrg === org.id}
                    onClick={() => handleOpenOrg(org.id)}
                    className="text-xs px-2 py-1 bg-indigo-600 text-white rounded-md disabled:opacity-50"
                  >
                    Open
                  </button>
                  {running ? (
                    <button
                      type="button"
                      disabled={busyOrg === org.id}
                      onClick={() => handleStopOrg(org.id)}
                      className="text-xs px-2 py-1 border border-slate-300 rounded-md"
                    >
                      Stop
                    </button>
                  ) : (
                    <button
                      type="button"
                      disabled={busyOrg === org.id}
                      onClick={() => handleStartOrg(org.id)}
                      className="text-xs px-2 py-1 border border-emerald-600 text-emerald-800 rounded-md"
                    >
                      Start
                    </button>
                  )}
                  <button
                    type="button"
                    disabled={busyOrg === org.id}
                    onClick={() => handleRenameOrg(org.id, org.display_name)}
                    className="text-xs px-2 py-1 border border-slate-300 rounded-md"
                  >
                    Rename
                  </button>
                  <button
                    type="button"
                    disabled={busyOrg === org.id}
                    onClick={() => setConnectionOrgId((prev) => (prev === org.id ? null : org.id))}
                    className="text-xs px-2 py-1 border border-indigo-300 text-indigo-800 rounded-md"
                    aria-expanded={connectionOrgId === org.id}
                  >
                    Connection
                  </button>
                  <button
                    type="button"
                    disabled={busyOrg === org.id}
                    onClick={() => handleDeleteOrg(org.id)}
                    className="text-xs px-2 py-1 border border-red-300 text-red-700 rounded-md"
                  >
                    Delete
                  </button>
                </div>
                {connectionOrgId === org.id && (
                  <div className="w-full basis-full pt-2">
                    <OrgConnectionDetails
                      key={org.id}
                      orgId={org.id}
                      orgDisplayName={org.display_name}
                      organizations={organizations}
                      defaultOpen
                    />
                  </div>
                )}
              </li>
            )
          })}
        </ul>
      </div>

      {activeOrg && (
        <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Active organization</p>
              <h3 className="text-sm font-semibold text-slate-900">{activeOrg.display_name}</h3>
            </div>
            <div className="flex flex-wrap gap-2">
              <button
                type="button"
                onClick={handleSync}
                disabled={busyOrg === 'sync'}
                className="text-xs text-indigo-600 hover:text-indigo-800"
              >
                Link disk libraries
              </button>
              <button
                type="button"
                onClick={handleMigrateLegacy}
                disabled={busyOrg === 'migrate'}
                className="text-xs text-indigo-600 hover:text-indigo-800"
              >
                Migrate legacy index
              </button>
              <button
                type="button"
                onClick={handleRetag}
                disabled={busyOrg === 'retag'}
                className="text-xs text-indigo-600 hover:text-indigo-800"
              >
                Re-tag chunks
              </button>
            </div>
          </div>
          <OrgStructureSummary orgId={activeOrgId} orgDisplayName={activeOrg.display_name} />
          <OrgConnectionDetails
            orgId={activeOrgId}
            orgDisplayName={activeOrg.display_name}
            organizations={organizations}
            defaultOpen={false}
          />
        </div>
      )}
    </div>
  )
}
