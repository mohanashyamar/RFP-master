import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import { OrgStatusBadges } from '../../components/OrgStatusBadges'
import { buildTenantRoutes } from '../../components/navigation/nav-routes'
import { useOrg } from '../../context/OrgContext'
import { deriveQueryGate, isOrgWarm } from '../../lib/org-status'
import { buildWorkspaceSignInUrl } from '../../lib/workspace-sign-in-url'
import { OrgConnectionDetails } from './OrgConnectionDetails'
import {
  createOrganization,
  deleteOrganizationApi,
  loadCursorMcpConfig,
  startOrganization,
  stopOrganization,
  updateOrganizationApi,
} from '../../studio/org-api'

export const OrganizationsPanel = () => {
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const {
    organizations,
    activeOrgId,
    setActiveOrgId,
    refetchOrganizations,
    isLoading: orgsLoading,
  } = useOrg()
  const [busyOrg, setBusyOrg] = useState('')
  const [newOrgName, setNewOrgName] = useState('')
  const [connectionOrgId, setConnectionOrgId] = useState(null)
  const [menuOrgId, setMenuOrgId] = useState(null)
  const [copyingMcpAll, setCopyingMcpAll] = useState(false)

  const handleOpenOrg = async (orgId) => {
    setBusyOrg(orgId)
    try {
      await setActiveOrgId(orgId, { navigate: false })
      navigate(buildTenantRoutes(orgId).organizationStructure)
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusyOrg('')
    }
  }

  const handleWarmOrg = async (orgId) => {
    setBusyOrg(orgId)
    try {
      await startOrganization(orgId)
      await refetchOrganizations()
      queryClient.invalidateQueries({ queryKey: ['workspace', 'structure'] })
      queryClient.invalidateQueries({ queryKey: ['projects-list'] })
      toast.success('Organization warmed')
    } catch (err) {
      toast.error(err.message)
      await refetchOrganizations()
    } finally {
      setBusyOrg('')
    }
  }

  const handleBlockOrg = async (orgId) => {
    if (
      !globalThis.confirm(
        'Block this organization? Queries and MCP tools will be rejected until you unblock.',
      )
    ) {
      return
    }
    setBusyOrg(orgId)
    try {
      await stopOrganization(orgId)
      await refetchOrganizations()
      queryClient.invalidateQueries({ queryKey: ['projects-list'] })
      toast.success('Organization blocked')
    } catch (err) {
      toast.error(err.message)
    } finally {
      setBusyOrg('')
    }
  }

  const handleUnblockOrg = async (orgId) => {
    setBusyOrg(orgId)
    try {
      await startOrganization(orgId)
      await refetchOrganizations()
      queryClient.invalidateQueries({ queryKey: ['projects-list'] })
      toast.success('Organization unblocked')
    } catch (err) {
      toast.error(err.message)
      await refetchOrganizations()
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
        await setActiveOrgId(res.organization.id, { navigate: false })
        navigate(buildTenantRoutes(res.organization.id).organizationStructure)
        const signInUrl = buildWorkspaceSignInUrl(res.organization.id)
        toast.success('Organization created', {
          description: `Workspace sign-in: ${signInUrl}`,
          duration: 10000,
        })
      } else {
        toast.success('Organization created')
      }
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
      setMenuOrgId(null)
    }
  }

  const handleCopySignInUrl = async (orgId, displayName) => {
    const signInUrl = buildWorkspaceSignInUrl(orgId)
    try {
      await globalThis.navigator.clipboard.writeText(signInUrl)
      toast.success(`Copied workspace sign-in URL for ${displayName || orgId}`)
    } catch (err) {
      toast.error(err.message || 'Could not copy sign-in URL')
    } finally {
      setMenuOrgId(null)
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

  const toggleMenu = (orgId) => {
    setMenuOrgId((prev) => (prev === orgId ? null : orgId))
    setConnectionOrgId(null)
  }

  const openConnectionFromMenu = (orgId) => {
    setMenuOrgId(null)
    setConnectionOrgId((prev) => (prev === orgId ? null : orgId))
  }
  const renderOrgActionButton = ({ blocked, warm, org, gate, busyOrg, handleUnblockOrg, handleBlockOrg, handleWarmOrg }) => {
    if (blocked) {
      return (
        <button
          type="button"
          disabled={busyOrg === org.id}
          onClick={() => handleUnblockOrg(org.id)}
          className="text-xs px-2 py-1 border border-emerald-600 text-emerald-800 rounded-md"
        >
          Unblock
        </button>
      )
    }
    if (warm) {
      return (
        <button
          type="button"
          disabled={busyOrg === org.id}
          onClick={() => handleBlockOrg(org.id)}
          className="text-xs px-2 py-1 border border-slate-300 rounded-md"
        >
          Block
        </button>
      )
    }
    return (
      <button
        type="button"
        disabled={busyOrg === org.id || gate === 'error'}
        onClick={() => handleWarmOrg(org.id)}
        className="text-xs px-2 py-1 border border-emerald-600 text-emerald-800 rounded-md disabled:opacity-50"
      >
        Warm
      </button>
    )
  }

  if (orgsLoading && !organizations.length) {
    return <p className="text-sm text-slate-500">Loading organizations…</p>
  }

  return (
    <div className="space-y-4">
      <div className="bg-white border border-slate-200 rounded-xl p-5 space-y-3">
        <div className="flex flex-wrap items-center justify-between gap-2">
          <p className="text-xs font-medium text-slate-500 uppercase tracking-wide">Tenants</p>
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
            const gate = deriveQueryGate(org)
            const isActive = org.id === activeOrgId
            const warm = isOrgWarm(org)
            const blocked = gate === 'blocked'
            return (
              <li
                key={org.id}
                className={`flex flex-wrap items-center gap-2 text-sm border rounded-lg px-3 py-2 ${
                  isActive ? 'border-indigo-300 bg-indigo-50/40' : 'border-slate-100'
                }`}
              >
                <span className="font-medium text-slate-800">{org.display_name}</span>
                {isActive && (
                  <span className="text-xs text-indigo-600 font-medium">Active</span>
                )}
                <OrgStatusBadges org={org} />
                {org.cache_warning && (
                  <span className="text-xs text-amber-700" title="Collection count exceeds vector cache budget">
                    cache limit
                  </span>
                )}
                {org.runtime_error && (
                  <span className="text-xs text-amber-800 truncate max-w-xs" title={org.runtime_error}>
                    {org.runtime_error}
                  </span>
                )}
                <div className="ml-auto flex gap-1 relative">
                  <button
                    type="button"
                    disabled={busyOrg === org.id}
                    onClick={() => handleOpenOrg(org.id)}
                    className="text-xs px-2 py-1 bg-indigo-600 text-white rounded-md disabled:opacity-50"
                  >
                    Open
                  </button>
                  {renderOrgActionButton({
                    blocked,
                    warm,
                    org,
                    gate,
                    busyOrg,
                    handleUnblockOrg,
                    handleBlockOrg,
                    handleWarmOrg,
                  })}
                  <button
                    type="button"
                    disabled={busyOrg === org.id}
                    onClick={() => toggleMenu(org.id)}
                    className="text-xs px-2 py-1 border border-slate-300 rounded-md"
                    aria-expanded={menuOrgId === org.id}
                    aria-label={`More actions for ${org.display_name}`}
                  >
                    ···
                  </button>
                  {menuOrgId === org.id && (
                    <div className="absolute right-0 top-full mt-1 z-10 bg-white border border-slate-200 rounded-md shadow-lg py-1 min-w-[9rem]">
                      <button
                        type="button"
                        className="block w-full text-left text-xs px-3 py-1.5 hover:bg-slate-50"
                        onClick={() => handleCopySignInUrl(org.id, org.display_name)}
                      >
                        Copy sign-in URL
                      </button>
                      <button
                        type="button"
                        className="block w-full text-left text-xs px-3 py-1.5 hover:bg-slate-50"
                        onClick={() => openConnectionFromMenu(org.id)}
                      >
                        Connection
                      </button>
                      <button
                        type="button"
                        className="block w-full text-left text-xs px-3 py-1.5 hover:bg-slate-50"
                        onClick={() => handleRenameOrg(org.id, org.display_name)}
                      >
                        Rename
                      </button>
                      <button
                        type="button"
                        className="block w-full text-left text-xs px-3 py-1.5 text-red-700 hover:bg-red-50"
                        onClick={() => {
                          setMenuOrgId(null)
                          handleDeleteOrg(org.id)
                        }}
                      >
                        Delete
                      </button>
                    </div>
                  )}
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
    </div>
  )
}
