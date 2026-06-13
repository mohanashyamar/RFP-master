import { requestJson } from '../lib/api-client'

export const getOrgIngestOps = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/ingest/ops`)

export const listOrgIngestDlq = (orgId, limit = 50) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/ingest/dlq?limit=${encodeURIComponent(String(limit))}`,
  )

export const requeueOrgIngestDlqJob = (orgId, jobId) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/ingest/dlq/${encodeURIComponent(jobId)}/requeue`,
    { method: 'POST' },
  )

export const getProjectReindexRequired = (orgId, projectId) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/projects/${encodeURIComponent(projectId)}/ingest/reindex-required`,
  )
