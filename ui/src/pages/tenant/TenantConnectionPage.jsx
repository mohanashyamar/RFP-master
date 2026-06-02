import { useOrg } from '../../context/OrgContext'
import { OrgConnectionDetails } from '../dashboard/OrgConnectionDetails'

export const TenantConnectionPage = () => {
  const { activeOrgId, organizations } = useOrg()
  const activeOrg = organizations.find((o) => o.id === activeOrgId)

  if (!activeOrgId || !activeOrg) {
    return <p className="text-sm text-slate-500">No organization selected.</p>
  }

  return (
    <div className="max-w-2xl space-y-4">
      <h2 className="text-lg font-semibold text-slate-900">Connect your AI assistant</h2>
      <p className="text-sm text-slate-600">
        API endpoints and MCP configuration for {activeOrg.display_name}. Use these to connect
        Cursor, Claude Desktop, or any MCP client to your entire knowledge base.
      </p>
      <OrgConnectionDetails
        orgId={activeOrgId}
        orgDisplayName={activeOrg.display_name}
        organizations={organizations}
        defaultOpen
      />
    </div>
  )
}
