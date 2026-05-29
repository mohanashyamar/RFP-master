import { useEffect, useRef } from 'react'
import { useNavigate, useParams } from 'react-router-dom'
import { toast } from 'sonner'
import { useOrg } from '../context/OrgContext'

/**
 * When active org changes, ensure route projectId belongs to that org.
 * Redirects to /libraries if the library is not in the new org's structure.
 */
export const useOrgLibraryRouteGuard = (libraries) => {
  const { projectId: routeProjectId } = useParams()
  const navigate = useNavigate()
  const { activeOrgId, setActiveOrgId } = useOrg()
  const prevOrgIdRef = useRef(activeOrgId)

  useEffect(() => {
    const prev = prevOrgIdRef.current
    if (!prev || prev === activeOrgId || !routeProjectId) {
      prevOrgIdRef.current = activeOrgId
      return
    }
    const stillVisible = libraries.some((lib) => lib.project_id === routeProjectId)
    if (!stillVisible) {
      const ok = globalThis.confirm(
        'Switching organization closes the current library workspace. Continue?',
      )
      if (!ok) {
        setActiveOrgId(prev).catch(() => {})
        return
      }
      toast.info('Returned to library list for the selected organization.')
      navigate('/app/libraries', { replace: true })
    }
    prevOrgIdRef.current = activeOrgId
  }, [activeOrgId, routeProjectId, libraries, navigate, setActiveOrgId])
}
