import { requestJson } from './api-client'

export const getAdminOrgFeatures = (orgId) =>
  requestJson(`/api/admin/organizations/${encodeURIComponent(orgId)}/features`)

export const patchAdminOrgFeatures = (orgId, body) =>
  requestJson(`/api/admin/organizations/${encodeURIComponent(orgId)}/features`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })

export const getAdminOrgBm25 = (orgId) =>
  requestJson(`/api/admin/organizations/${encodeURIComponent(orgId)}/bm25`)

export const patchAdminOrgBm25 = (orgId, body) =>
  requestJson(`/api/admin/organizations/${encodeURIComponent(orgId)}/bm25`, {
    method: 'PATCH',
    body: JSON.stringify(body),
  })

export const deleteAdminOrgBm25 = (orgId) =>
  requestJson(`/api/admin/organizations/${encodeURIComponent(orgId)}/bm25`, {
    method: 'DELETE',
  })
