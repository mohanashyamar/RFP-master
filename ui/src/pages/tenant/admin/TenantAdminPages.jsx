import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { PageHeader } from '../../../components/PageHeader'
import { OrgAiBehaviorPanel } from '../../../components/org/OrgAiBehaviorPanel'
import { OrgApiKeysPanel } from '../../../components/org/OrgApiKeysPanel'
import { OrgAuditEventsPanel } from '../../../components/org/OrgAuditEventsPanel'
import { OrgAuditRetentionPanel } from '../../../components/org/OrgAuditRetentionPanel'
import { OrgConnectorsPanel } from '../../../components/org/OrgConnectorsPanel'
import { OrgIngestConfigPanel } from '../../../components/org/OrgIngestConfigPanel'
import { OrgRateLimitPanel } from '../../../components/org/OrgRateLimitPanel'
import { OrgRetrievalConfigPanel } from '../../../components/org/OrgRetrievalConfigPanel'
import { OrgRolesPanel } from '../../../components/org/OrgRolesPanel'
import { OrgSecurityPanel } from '../../../components/org/OrgSecurityPanel'
import { OrgSsoPanel } from '../../../components/org/OrgSsoPanel'
import { OrgTelemetryPanel } from '../../../components/org/OrgTelemetryPanel'
import { OrgWebhookPanel } from '../../../components/org/OrgWebhookPanel'
import { useOrg } from '../../../context/OrgContext'
import { useOrgRole } from '../../../hooks/useOrgRole'
import { runOrgRetag, runOrgSyncProjects } from '../../../lib/org-maintenance'
import { OrgMembersPanel } from '../OrgMembersPanel'

const useAdminOrg = () => {
  const { activeOrgId } = useOrg()
  const role = useOrgRole(activeOrgId)
  return { activeOrgId, role }
}

export const TenantAdminMembersPage = () => {
  const { activeOrgId, role } = useAdminOrg()
  return (
    <div className="space-y-4">
      <PageHeader
        title="Members and roles"
        description="Invite people, set roles, and review who can use this organization."
      />
      <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
        <OrgMembersPanel orgId={activeOrgId} />
      </section>
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <OrgRolesPanel orgId={activeOrgId} readOnly={!role.canManageSettings} />
      </section>
    </div>
  )
}

export const TenantAdminSecurityPage = () => {
  const { activeOrgId, role } = useAdminOrg()
  const readOnly = !role.canManageSettings && !role.isOrgAdmin
  return (
    <div className="space-y-4">
      <PageHeader
        title="Security and SSO"
        description="Sign-in policy, single sign-on, API keys, and rate limits for this organization."
      />
      <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
        <OrgSsoPanel orgId={activeOrgId} readOnly={readOnly} />
        <OrgSecurityPanel orgId={activeOrgId} readOnly={readOnly} />
        <OrgApiKeysPanel orgId={activeOrgId} readOnly={readOnly} />
        <OrgRateLimitPanel orgId={activeOrgId} readOnly={readOnly} />
      </section>
    </div>
  )
}

export const TenantAdminModelsPage = () => {
  const { activeOrgId, role } = useAdminOrg()
  const readOnly = !role.canManageSettings
  return (
    <div className="space-y-4">
      <PageHeader
        title="Models and retrieval"
        description="Retrieval defaults, answer behavior, and telemetry for this organization."
      />
      <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
        <OrgRetrievalConfigPanel orgId={activeOrgId} readOnly={readOnly} />
        <OrgAiBehaviorPanel orgId={activeOrgId} readOnly={readOnly} />
        <OrgTelemetryPanel orgId={activeOrgId} readOnly={readOnly} />
      </section>
    </div>
  )
}

export const TenantAdminIngestPage = () => {
  const { activeOrgId, role } = useAdminOrg()
  const queryClient = useQueryClient()
  const [busy, setBusy] = useState('')
  const ingestReadOnly = !role.canManageIngest
  const settingsReadOnly = !role.canManageSettings && !role.isOrgAdmin

  const runMaintenance = async (kind, action) => {
    if (!activeOrgId) return
    setBusy(kind)
    try {
      await action()
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusy('')
    }
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Ingest and connectors"
        description="Upload rules, connectors, webhooks, and library maintenance."
      />
      <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
        <OrgIngestConfigPanel orgId={activeOrgId} readOnly={ingestReadOnly} />
        <OrgConnectorsPanel orgId={activeOrgId} readOnly={settingsReadOnly} />
        <OrgWebhookPanel orgId={activeOrgId} readOnly={settingsReadOnly} />
      </section>
      {role.canManageStructure ? (
        <section className="space-y-3 rounded-xl border border-slate-200 bg-white p-5">
          <h2 className="text-sm font-medium text-slate-800">Maintenance</h2>
          <div className="flex flex-wrap gap-3">
            <button
              type="button"
              disabled={busy === 'sync'}
              onClick={() => runMaintenance('sync', () => runOrgSyncProjects(activeOrgId, queryClient))}
              className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50 disabled:opacity-50"
            >
              Link disk libraries
            </button>
            <button
              type="button"
              disabled={busy === 'retag'}
              onClick={() => runMaintenance('retag', () => runOrgRetag(activeOrgId))}
              className="rounded-md border border-slate-300 px-3 py-1.5 text-sm hover:bg-slate-50 disabled:opacity-50"
            >
              Re-tag chunks
            </button>
          </div>
        </section>
      ) : null}
    </div>
  )
}

export const TenantAdminAuditPage = () => {
  const { activeOrgId, role } = useAdminOrg()
  return (
    <div className="space-y-4">
      <PageHeader
        title="Audit"
        description="Recent organization activity and how long audit records are kept."
      />
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <OrgAuditEventsPanel orgId={activeOrgId} />
      </section>
      <section className="rounded-xl border border-slate-200 bg-white p-5">
        <OrgAuditRetentionPanel orgId={activeOrgId} readOnly={!role.canManageSettings} />
      </section>
    </div>
  )
}
