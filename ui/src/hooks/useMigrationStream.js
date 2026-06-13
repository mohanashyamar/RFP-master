import { useEffect, useRef, useState } from 'react'
import { requestJson, subscribeAuthenticatedSse } from '../lib/api-client'
import { getActiveOrgId } from '../lib/active-org-id'

const TERMINAL_STATUSES = new Set(['COMPLETE', 'FAILED'])

const parseProgressPayload = (raw) => {
  if (!raw) return null
  try {
    return JSON.parse(raw)
  } catch {
    return null
  }
}

export const useMigrationStream = (jobId, orgId) => {
  const [progress, setProgress] = useState(null)
  const [status, setStatus] = useState('IDLE')
  const [error, setError] = useState(null)
  const pollRef = useRef(null)
  const sourceRef = useRef(null)

  useEffect(() => {
    if (!jobId || !orgId) {
      return undefined
    }
    let cancelled = false

    const applyPayload = (payload) => {
      if (!payload || cancelled) return
      setProgress(payload)
      const nextStatus = String(payload.status || 'MIGRATING')
      setStatus(nextStatus)
      if (payload.error) {
        setError(String(payload.error))
      }
      if (TERMINAL_STATUSES.has(nextStatus)) {
        if (pollRef.current) {
          globalThis.clearInterval(pollRef.current)
          pollRef.current = null
        }
        if (sourceRef.current) {
          sourceRef.current.abort()
          sourceRef.current = null
        }
      }
    }

    const pollStatus = async () => {
      try {
        const payload = await requestJson(
          `/api/database/migration/status?job_id=${encodeURIComponent(jobId)}&org_id=${encodeURIComponent(orgId)}`,
          { headers: { 'X-Org-Id': orgId } },
        )
        applyPayload(payload)
      } catch (err) {
        setError(String(err?.message || err))
      }
    }

    const openStream = async () => {
      const controller = new AbortController()
      sourceRef.current = controller
      try {
        await subscribeAuthenticatedSse(
          `/api/database/migration/stream?job_id=${encodeURIComponent(jobId)}&org_id=${encodeURIComponent(orgId)}`,
          {
            signal: controller.signal,
            onEvent: (raw) => applyPayload(parseProgressPayload(raw)),
            onError: () => {
              if (!pollRef.current) {
                pollRef.current = globalThis.setInterval(pollStatus, 3000)
              }
            },
          },
        )
      } catch {
        if (!pollRef.current) {
          pollRef.current = globalThis.setInterval(pollStatus, 3000)
        }
      }
    }

    openStream()

    return () => {
      cancelled = true
      if (pollRef.current) {
        globalThis.clearInterval(pollRef.current)
        pollRef.current = null
      }
      if (sourceRef.current) {
        sourceRef.current.abort()
        sourceRef.current = null
      }
    }
  }, [jobId, orgId])

  return { progress, status, error }
}

export const fetchActiveVectorBackend = async (orgId) => {
  const resolvedOrgId = orgId || getActiveOrgId()
  return requestJson(
    `/api/database/backend/active?org_id=${encodeURIComponent(resolvedOrgId)}`,
    { headers: { 'X-Org-Id': resolvedOrgId } },
  )
}

export const switchVectorBackend = async ({ orgId, targetBackend, collectionName }) => {
  const resolvedOrgId = orgId || getActiveOrgId()
  const body = {
    org_id: resolvedOrgId,
    target_backend: targetBackend,
  }
  if (collectionName) {
    body.collection_name = collectionName
  }
  return requestJson('/api/database/backend/switch', {
    method: 'POST',
    headers: { 'X-Org-Id': resolvedOrgId },
    body: JSON.stringify(body),
  })
}
