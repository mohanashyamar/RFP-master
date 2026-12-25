import { PageHeader } from '../../components/PageHeader'
import { MyMcpKeysPanel } from '../../components/org/MyMcpKeysPanel'
import { useOrg } from '../../context/OrgContext'
import { OrgConnectionDetails } from '../dashboard/OrgConnectionDetails'

export const TenantConnectionPage = () => {
  const { activeOrgId, organizations } = useOrg()
  const activeOrg = organizations.find((org) => org.id === activeOrgId)

  if (!activeOrgId || !activeOrg) {
    return <p className="text-sm text-slate-500">No organization selected.</p>
  }

  return (
    <div className="space-y-4">
      <PageHeader
        title="Assistants and API"
        description={`Connect Cursor, Claude Desktop, or another MCP client to ${activeOrg.display_name}.`}
      />
      <section className="space-y-4 rounded-xl border border-slate-200 bg-white p-5">
        <MyMcpKeysPanel orgId={activeOrgId} />
      </section>
      <OrgConnectionDetails
        orgId={activeOrgId}
        orgDisplayName={activeOrg.display_name}
        organizations={organizations}
        defaultOpen
      />
    </div>
  )
}
