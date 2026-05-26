import PropTypes from 'prop-types'
import { useEffect, useRef, useState } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { useQuery, useQueryClient } from '@tanstack/react-query'
import { ProjectStatusBadge } from '../../components/ProjectStatusBadge'
import { useOrg } from '../../context/OrgContext'
import { useWorkspaceStructure } from '../../hooks/useApiQuery'
import { listProjects } from '../../studio/api'
import { DuplicateLibraryDialog } from './DuplicateLibraryDialog'
import { LibraryBuilder } from './LibraryBuilder'
import LibraryOperate from './LibraryOperate'

export const LibrariesHub = ({ initialMode = 'operate' }) => {
  const { projectId: routeProjectId } = useParams()
  const navigate = useNavigate()
  const queryClient = useQueryClient()
  const { activeOrgId, setActiveOrgId } = useOrg()
  const { data: structureData, refetch } = useWorkspaceStructure(activeOrgId)
  const { data: projectsData } = useQuery({
    queryKey: ['projects-list', activeOrgId],
    queryFn: () => listProjects(activeOrgId),
    refetchInterval: 10_000,
  })
  const runningIds = new Set(projectsData?.running_project_ids || [])
  const [mode, setMode] = useState(initialMode)
  const [error, setError] = useState('')
  const [duplicateOpen, setDuplicateOpen] = useState(false)
  const prevOrgIdRef = useRef(activeOrgId)

  const libraries = (structureData?.structure?.nodes || []).filter((n) => n.project_id)
  const selectedId = routeProjectId || ''
  const selected = libraries.find((l) => l.project_id === selectedId)

  useEffect(() => {
    setMode(initialMode)
  }, [initialMode, selectedId])

  const handleSelectLibrary = (id) => {
    if (!id) {
      navigate('/libraries')
      return
    }
    const suffix = mode === 'builder' ? '/pipeline' : ''
    navigate(`/libraries/${encodeURIComponent(id)}${suffix}`)
  }

  const handleModeChange = (nextMode) => {
    setMode(nextMode)
    if (!selectedId) return
    navigate(
      nextMode === 'builder'
        ? `/libraries/${encodeURIComponent(selectedId)}/pipeline`
        : `/libraries/${encodeURIComponent(selectedId)}`,
    )
  }

  useEffect(() => {
    refetch().catch((e) => setError(e.message))
  }, [refetch])

  useEffect(() => {
    const prev = prevOrgIdRef.current
    if (prev && prev !== activeOrgId && routeProjectId && mode === 'builder') {
      const stillVisible = libraries.some((lib) => lib.project_id === routeProjectId)
      if (!stillVisible) {
        const ok = window.confirm(
          'Switching organization closes the library pipeline for the previous org. Continue?',
        )
        if (!ok) {
          setActiveOrgId(prev).catch(() => {})
          return
        }
        navigate('/libraries')
      }
    }
    prevOrgIdRef.current = activeOrgId
  }, [activeOrgId, routeProjectId, mode, libraries, navigate, setActiveOrgId])

  useEffect(() => {
    if (!routeProjectId && libraries[0]?.project_id) {
      navigate(`/libraries/${encodeURIComponent(libraries[0].project_id)}`, { replace: true })
    }
  }, [routeProjectId, libraries, navigate])

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap gap-3 items-end">
        <label className="text-sm font-medium text-slate-700">
          Document library
          <select
            value={selectedId}
            onChange={(e) => handleSelectLibrary(e.target.value)}
            className="mt-1 block border border-slate-300 rounded-lg px-3 py-2 text-sm min-w-[14rem]"
          >
            <option value="">— Select —</option>
            {libraries.map((lib) => {
              const label = lib.display_name || lib.project_id
              const running = runningIds.has(lib.project_id)
              return (
                <option key={lib.project_id} value={lib.project_id}>
                  {running ? `● ${label}` : `○ ${label}`}
                </option>
              )
            })}
          </select>
        </label>
        <div className="flex gap-2">
          <button
            type="button"
            onClick={() => handleModeChange('operate')}
            className={`px-3 py-1.5 text-sm rounded-lg ${mode === 'operate' ? 'bg-indigo-600 text-white' : 'bg-slate-200'}`}
          >
            Operate
          </button>
          <button
            type="button"
            onClick={() => handleModeChange('builder')}
            className={`px-3 py-1.5 text-sm rounded-lg ${mode === 'builder' ? 'bg-indigo-600 text-white' : 'bg-slate-200'}`}
          >
            Pipeline
          </button>
          {selectedId && (
            <button
              type="button"
              onClick={() => setDuplicateOpen(true)}
              className="px-3 py-1.5 text-sm border border-slate-300 rounded-lg hover:bg-white text-slate-700"
            >
              Duplicate library
            </button>
          )}
        </div>
        {selectedId && (
          <ProjectStatusBadge
            status={runningIds.has(selectedId) ? 'running' : 'stopped'}
          />
        )}
      </div>
      <DuplicateLibraryDialog
        open={duplicateOpen}
        sourceProjectId={selectedId}
        sourceDisplayName={selected?.display_name}
        onClose={() => setDuplicateOpen(false)}
        onSuccess={(newId) => {
          queryClient.invalidateQueries({ queryKey: ['workspace', 'structure'] })
          refetch()
          navigate(`/libraries/${encodeURIComponent(newId)}`)
        }}
      />
      {error && <p className="text-sm text-red-700 bg-red-50 p-3 rounded-lg">{error}</p>}
      {mode === 'operate' && (
        <LibraryOperate
          projectId={selectedId}
          displayName={selected?.display_name}
        />
      )}
      {mode === 'builder' && (
        <LibraryBuilder projectId={selectedId} displayName={selected?.display_name} />
      )}
    </div>
  )
}

LibrariesHub.propTypes = {
  initialMode: PropTypes.oneOf(['operate', 'builder']),
}
