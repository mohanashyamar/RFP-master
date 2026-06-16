import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { OrgStatusBadges } from '../../components/OrgStatusBadges'
import { useTenantRoutes } from '../../hooks/useTenantRoutes'
import { useOrg } from '../../context/OrgContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { deriveWarmState } from '../../lib/org-status'
import { runOrgRetag, runOrgSyncProjects } from '../../lib/org-maintenance'
import { listProjects } from '../../studio/api'
import { OrgConnectionDetails } from '../dashboard/OrgConnectionDetails'
import { useOrgRole } from '../../hooks/useOrgRole'
import { OrgMembersPanel } from './OrgMembersPanel'
import { OrgRateLimitPanel } from '../../components/org/OrgRateLimitPanel'
import { OrgApiKeysPanel } from '../../components/org/OrgApiKeysPanel'
import { OrgIngestConfigPanel } from '../../components/org/OrgIngestConfigPanel'
import { OrgWebhookPanel } from '../../components/org/OrgWebhookPanel'
import { OrgSecurityPanel } from '../../components/org/OrgSecurityPanel'
import { OrgConnectorsPanel } from '../../components/org/OrgConnectorsPanel'
import { OrgSsoPanel } from '../../components/org/OrgSsoPanel'
import { OrgTelemetryPanel } from '../../components/org/OrgTelemetryPanel'
import { OrgRetrievalConfigPanel } from '../../components/org/OrgRetrievalConfigPanel'
import { OrgAiBehaviorPanel } from '../../components/org/OrgAiBehaviorPanel'
import { OrgRolesPanel } from '../../components/org/OrgRolesPanel'
import { OrgAuditRetentionPanel } from '../../components/org/OrgAuditRetentionPanel'
import { MyMcpKeysPanel } from '../../components/org/MyMcpKeysPanel'

export const TenantHomePage = () => {
  const routes = useTenantRoutes()
  const queryClient = useQueryClient()
  const { organizations, activeOrgId } = useOrg()
  const { canManageStructure, canManageMembers, canManageSettings, canManageIngest } = useOrgRole(activeOrgId)
  const orgAdminReadOnly = !canManageStructure
  const settingsReadOnly = !canManageSettings
  const ingestReadOnly = !canManageIngest
  const activeOrg = organizations.find((o) => o.id === activeOrgId)
  const [busy, setBusy] = useState('')
  const { data: structureData } = useWorkspaceStructure(activeOrgId)
  const { data: projectsData } = useQuery({
    queryKey: ['projects-list', activeOrgId],
    queryFn: () => listProjects(activeOrgId),
    enabled: Boolean(activeOrgId),
  })
  const libraries = (structureData?.structure?.nodes || []).filter((n) => n.project_id)
  const runningIds = new Set(projectsData?.running_project_ids || [])
  const projectById = new Map((projectsData?.projects || []).map((p) => [p.project_id, p]))
  const warmHint =
    deriveWarmState(activeOrg) === 'cold'
      ? 'Cold — first query may load your index'
      : null

  const handleRetag = async () => {
    if (!activeOrgId) return
    setBusy('retag')
    try {
      await runOrgRetag(activeOrgId)
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusy('')
    }
  }

  const handleSync = async () => {
    if (!activeOrgId) return
    setBusy('sync')
    try {
      await runOrgSyncProjects(activeOrgId, queryClient)
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusy('')
    }
  }

  if (!activeOrg) {
    return <p className="text-sm text-slate-500">No organization selected.</p>
  }

  return (
    <div className="space-y-6 max-w-4xl">
      <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-2">
        <h2 className="text-lg font-semibold text-slate-900">{activeOrg.display_name}</h2>
        <div className="flex flex-wrap items-center gap-2">
          <OrgStatusBadges org={activeOrg} />
          {warmHint && <span className="text-xs text-slate-500">{warmHint}</span>}
        </div>
      </section>

      <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
        <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Libraries</p>
        <div className="grid gap-3 sm:grid-cols-2 lg:grid-cols-3">
          {libraries.map((node) => {
            const pid = node.project_id
            const summary = projectById.get(pid)
            const warm = runningIds.has(pid)
            const chunks = summary?.indexed_chunks ?? 0
            return (
              <div
                key={node.id}
                className="border border-slate-200 rounded-lg p-3 flex flex-col gap-2"
              >
                <div className="flex items-center justify-between gap-2">
                  <span className="font-medium text-slate-800 text-sm">{node.display_name}</span>
                  <span
                    className={`text-xs ${warm ? 'text-emerald-700' : 'text-slate-400'}`}
                  >
                    {warm ? 'Warm' : 'Cold'}
                  </span>
                </div>
                <p className="text-xs text-slate-500">
                  {summary?.has_index
                    ? `${Number(chunks).toLocaleString()} chunks indexed`
                    : 'Not indexed yet'}
                </p>
                <Link
                  to={routes.libraryDocuments(pid)}
                  className="text-xs text-indigo-600 hover:underline font-medium mt-auto"
                >
                  Open library →
                </Link>
              </div>
            )
          })}
          {canManageStructure && (
            <Link
              to={routes.libraries}
              className="border border-dashed border-slate-300 rounded-lg p-3 flex items-center justify-center text-sm text-indigo-600 hover:bg-slate-50 min-h-[6rem]"
            >
              + New library
            </Link>
          )}
        </div>
      </section>

      <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
        <p className="text-xs font-medium text-slate-500 uppercase tracking-wide mb-3">
          MCP access
        </p>
        <MyMcpKeysPanel orgId={activeOrgId} />
        <OrgConnectionDetails
          orgId={activeOrgId}
          orgDisplayName={activeOrg.display_name}
          organizations={organizations}
          defaultOpen={false}
        />
      </section>

      {canManageStructure && (
        <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-4">
          <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Organization settings</p>
          <OrgRateLimitPanel orgId={activeOrgId} readOnly={orgAdminReadOnly} />
          <OrgApiKeysPanel orgId={activeOrgId} readOnly={orgAdminReadOnly} />
          <OrgIngestConfigPanel orgId={activeOrgId} readOnly={ingestReadOnly} />
          <OrgWebhookPanel orgId={activeOrgId} readOnly={orgAdminReadOnly} />
          <OrgConnectorsPanel orgId={activeOrgId} readOnly={orgAdminReadOnly} />
          <OrgSsoPanel orgId={activeOrgId} readOnly={orgAdminReadOnly} />
          <OrgSecurityPanel orgId={activeOrgId} readOnly={orgAdminReadOnly} />
          <OrgTelemetryPanel orgId={activeOrgId} readOnly={settingsReadOnly} />
          <OrgRetrievalConfigPanel orgId={activeOrgId} readOnly={settingsReadOnly} />
          <OrgAiBehaviorPanel orgId={activeOrgId} readOnly={settingsReadOnly} />
          <OrgAuditRetentionPanel orgId={activeOrgId} readOnly={settingsReadOnly} />
          <OrgRolesPanel orgId={activeOrgId} readOnly={settingsReadOnly} />
        </section>
      )}

      {canManageMembers && (
        <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
          <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Access</p>
          <OrgMembersPanel orgId={activeOrgId} />
        </section>
      )}

      {canManageStructure && (
        <section className="bg-white border border-slate-200 rounded-xl p-5 space-y-2">
          <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Maintenance</p>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              disabled={busy === 'sync'}
              onClick={handleSync}
              className="text-xs px-3 py-1.5 border border-slate-300 rounded-md hover:bg-slate-50 disabled:opacity-50"
            >
              Link disk libraries
            </button>
            <button
              type="button"
              disabled={busy === 'retag'}
              onClick={handleRetag}
              className="text-xs px-3 py-1.5 border border-slate-300 rounded-md hover:bg-slate-50 disabled:opacity-50"
            >
              Re-tag chunks
            </button>
          </div>
        </section>
      )}
    </div>
  )
}
