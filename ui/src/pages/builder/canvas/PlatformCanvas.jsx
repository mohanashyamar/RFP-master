import PropTypes from 'prop-types'
import { useCallback, useEffect, useRef, useState } from 'react'
import { useSearchParams } from 'react-router-dom'
import { useSafeNavigate } from '../../../hooks/useSafeNavigate'
import { sanitizeInternalPath } from '../../../lib/safe-internal-path'
import { useTenantRoutes } from '../../../hooks/useTenantRoutes'
import { useOrg } from '../../../context/OrgContext'
import { useOrgRole } from '../../../hooks/useOrgRole'
import { OrgIngestDlqPanel } from '../../tenant/OrgIngestDlqPanel'
import { useWorkspaceStructure } from '../../../hooks/useApiQuery'
import { buildNodesById } from '../../studio/structure-utils'
import {
  getPlatformDesign,
  listCredentials,
} from '../../../studio/builder-api'
import { listModelsForRole } from '../../../studio/model-catalog-api'
import { PlatformInfrastructureCanvas } from '../platform/PlatformInfrastructureCanvas'
import { LibraryPipelineCanvas } from '../pipeline/LibraryPipelineCanvas'
import { NAV } from '../../../studio/copy'
import { SetupGuideStrip } from './SetupGuideStrip'
import { OrganizationStructureCanvas } from './OrganizationStructureCanvas'

export function PlatformCanvas({ view = 'structure' }) {
  const showStructure = view === 'structure'
  const showInfrastructure = view === 'infrastructure'
  const compactChrome = showStructure
  const routes = useTenantRoutes()
  const navigate = useSafeNavigate(routes.home)
  const { organizations, activeOrgId, setActiveOrgId } = useOrg()
  const canvasOrgId = activeOrgId
  const { canManageStructure, canManageMembers } = useOrgRole(canvasOrgId)
  const structureReadOnly = !canManageStructure

  const {
    data: structureData,
    isLoading: structureLoading,
    error: structureError,
    refetch: refetchStructure,
  } = useWorkspaceStructure(canvasOrgId)

  const [searchParams, setSearchParams] = useSearchParams()
  const pipelineProjectId = searchParams.get('pipeline') || ''

  const [design, setDesign] = useState(null)
  const [offlineModels, setOfflineModels] = useState({ embedding: [], rerank: [] })
  const [credentials, setCredentials] = useState([])
  const chromeRef = useRef(null)
  const treeSelectRef = useRef(null)

  const refreshInfraModels = useCallback(async () => {
    if (!canvasOrgId) return
    const [emb, rnk] = await Promise.all([
      listModelsForRole('embedding', { orgId: canvasOrgId }),
      listModelsForRole('rerank', { orgId: canvasOrgId }),
    ])
    setOfflineModels({ embedding: emb.models || [], rerank: rnk.models || [] })
  }, [canvasOrgId])

  useEffect(() => {
    if (!canvasOrgId) return
    Promise.all([
      getPlatformDesign(canvasOrgId),
      listModelsForRole('embedding', { orgId: canvasOrgId }),
      listModelsForRole('rerank', { orgId: canvasOrgId }),
      listCredentials(),
    ])
      .then(([d, emb, rnk, creds]) => {
        setDesign(d.design)
        setOfflineModels({ embedding: emb.models || [], rerank: rnk.models || [] })
        setCredentials(creds.credentials || [])
      })
      .catch((e) => console.error('Failed to load platform design:', e.message))
  }, [canvasOrgId])

  const structure = structureData?.structure
  const structureIssues = structureData?.issues ?? []
  const unplacedCount = structureData?.unplaced_count ?? 0
  const unplacedNodeIds = structureData?.unplaced_node_ids ?? []
  const flatNodes = structure?.nodes ?? []
  const nodesById = buildNodesById(flatNodes)
  const pipelineCollection = flatNodes.find((n) => n.project_id === pipelineProjectId)

  const handleGuideStepClick = useCallback(
    (step) => {
      if (step === 'org') {
        navigate(sanitizeInternalPath(routes.organizationStructure, routes.home))
        return
      }
      navigate(sanitizeInternalPath(routes.organizationInfrastructure, routes.home))
    },
    [navigate, routes],
  )

  const handleTreeSelectReady = useCallback((selectFn) => {
    treeSelectRef.current = selectFn
  }, [])

  const dbConfigured = Boolean(design?.blocks?.vector_store?.provider)
  const hasCollections = flatNodes.some((n) => n.type === 'collection')
  const modelsConfigured = Boolean(design?.blocks?.embedding_default?.model_id)
  const orgGuideState = (() => {
    if (hasCollections) return 'done'
    if (flatNodes.some((n) => n.type !== 'organization')) return 'warn'
    return 'todo'
  })()
  const connectState = (() => {
    if ((credentials?.length ?? 0) > 0) return 'done'
    if (modelsConfigured && hasCollections) return 'warn'
    return 'todo'
  })()
  const guideStates = {
    dbState: dbConfigured ? 'done' : 'todo',
    orgState: orgGuideState,
    modelsState: modelsConfigured ? 'done' : 'todo',
    connectState,
  }

  if (structureLoading) {
    return (
      <div className="flex items-center justify-center h-64 text-slate-500 text-sm">
        Loading workspace structure…
      </div>
    )
  }

  if (structureError && showStructure) {
    return (
      <div className="flex flex-col items-center justify-center gap-4 h-64 px-6 text-center">
        <p className="text-sm text-red-700 font-medium">Could not load organization structure</p>
        <p className="text-sm text-slate-600 max-w-md">{structureError.message}</p>
        <button
          type="button"
          onClick={() => refetchStructure()}
          className="px-4 py-2 text-sm font-medium text-white bg-indigo-600 hover:bg-indigo-700 rounded-lg"
        >
          Retry
        </button>
      </div>
    )
  }

  return (
    <div className={`flex flex-col ${compactChrome ? 'flex-1 min-h-0' : ''}`}>
      <div ref={chromeRef}>
        {(showStructure || showInfrastructure) && (
          <SetupGuideStrip {...guideStates} onStepClick={handleGuideStepClick} />
        )}
        {organizations.length > 1 && (
          <div className="px-4 py-2 border-b border-slate-200 bg-white flex items-center gap-2">
            <label htmlFor="platform-org-select" className="text-xs text-slate-500 font-medium">
              Organization
            </label>
            <select
              id="platform-org-select"
              value={canvasOrgId}
              onChange={(e) => setActiveOrgId(e.target.value).catch(() => {})}
              className="text-sm border border-slate-200 rounded-md px-2 py-1"
            >
              {organizations.map((org) => (
                <option key={org.id} value={org.id}>
                  {org.display_name}
                </option>
              ))}
            </select>
          </div>
        )}

        {showStructure && unplacedCount > 0 && (
          <div
            className="px-4 py-2 border-b border-amber-200 bg-amber-50 text-sm text-amber-950"
            role="alert"
          >
            <p className="font-medium">
              {unplacedCount}
              {' '}
              node
              {unplacedCount === 1 ? '' : 's'}
              {' '}
              need placement before org query and ingest.
            </p>
            <p className="text-xs mt-1 text-amber-900">
              Connect each unplaced node under the organization, a division, or a team on the canvas.
              Canvas layout is saved locally; hierarchy updates when you connect or remove links.
            </p>
            {unplacedNodeIds.length > 0 && (
              <div className="flex flex-wrap gap-1.5 mt-2">
                {unplacedNodeIds.map((nodeId) => {
                  const n = nodesById[nodeId]
                  if (!n) return null
                  return (
                    <button
                      key={nodeId}
                      type="button"
                      className="text-xs px-2 py-0.5 rounded-full bg-white border border-amber-300 hover:bg-amber-100"
                      onClick={() => treeSelectRef.current?.(nodeId)}
                    >
                      {n.display_name || nodeId}
                    </button>
                  )
                })}
              </div>
            )}
          </div>
        )}

        {showStructure && structureIssues.length > 0 && unplacedCount === 0 && (
          <ul className="px-4 py-2 border-b border-red-100 bg-red-50 space-y-1">
            {structureIssues
              .filter((issue) => issue.severity === 'block' && issue.code !== 'WORKSPACE_UNPLACED_NODE')
              .slice(0, 3)
              .map((issue) => (
                <li key={`${issue.code}-${issue.message}`} className="text-xs text-red-900">
                  {issue.message}
                </li>
              ))}
          </ul>
        )}

        {structureError && !showStructure && (
          <div className="px-4 py-2 bg-red-50 border-b border-red-200 text-sm text-red-700">
            {structureError?.message}
          </div>
        )}
      </div>

      {showStructure && pipelineProjectId && (
        <div className="flex-1 min-h-0 flex flex-col overflow-hidden border border-slate-200 rounded-lg bg-white shadow-sm p-4">
          <LibraryPipelineCanvas
            projectId={pipelineProjectId}
            displayName={pipelineCollection?.display_name}
            breadcrumbItems={[
              { id: 'org-structure', label: NAV.orgStructure },
              { id: 'pipeline', label: pipelineCollection?.display_name || pipelineProjectId },
            ]}
            onBreadcrumbNavigate={(item) => {
              if (item.id === 'org-structure') {
                setSearchParams((prev) => {
                  const next = new URLSearchParams(prev)
                  next.delete('pipeline')
                  return next
                })
              }
            }}
          />
        </div>
      )}

      {showStructure && !pipelineProjectId && (
        <OrganizationStructureCanvas
          canvasOrgId={canvasOrgId}
          structureReadOnly={structureReadOnly}
          canManageMembers={canManageMembers}
          compactChrome={compactChrome}
          structureData={structureData}
          chromeRef={chromeRef}
          chromeLayoutKey={organizations.length}
          onTreeSelectReady={handleTreeSelectReady}
        />
      )}

      {showInfrastructure && canManageMembers && canvasOrgId && (
        <OrgIngestDlqPanel orgId={canvasOrgId} />
      )}

      {showInfrastructure && design && (
        <div className="px-4 pb-4">
          <PlatformInfrastructureCanvas
            orgId={canvasOrgId}
            design={design}
            setDesign={setDesign}
            offlineModels={offlineModels}
            onModelsChanged={refreshInfraModels}
            readOnly={structureReadOnly}
            credentials={credentials}
            onCredentialsChange={setCredentials}
          />
        </div>
      )}
    </div>
  )
}

PlatformCanvas.propTypes = {
  view: PropTypes.oneOf(['structure', 'infrastructure']),
}
