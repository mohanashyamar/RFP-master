import { requestJson } from './api-client'

const adminPath = (suffix = '') => `/api/admin/vector-db${suffix}`

export const listVendorVectorDbs = () => requestJson(adminPath())

export const provisionVendorVectorDb = (body) =>
  requestJson(adminPath('/provision'), { method: 'POST', body: JSON.stringify(body) })

export const activateVendorVectorDb = (catalogId) =>
  requestJson(adminPath(`/${encodeURIComponent(catalogId)}/activate`), { method: 'PATCH' })

export const deactivateVendorVectorDb = (catalogId) =>
  requestJson(adminPath(`/${encodeURIComponent(catalogId)}/deactivate`), { method: 'PATCH' })

export const deleteVendorVectorDb = (catalogId) =>
  requestJson(adminPath(`/${encodeURIComponent(catalogId)}`), { method: 'DELETE' })

export const listOrgVectorDbs = (orgId) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/vector-db`)

export const connectOrgVectorDb = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/vector-db/connect`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const provisionOrgByodVectorDb = (orgId, body) =>
  requestJson(`/api/organizations/${encodeURIComponent(orgId)}/vector-db/byod`, {
    method: 'POST',
    body: JSON.stringify(body),
  })

export const updateOrgVectorDbCredentials = (orgId, catalogId, body) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/vector-db/${encodeURIComponent(catalogId)}/credentials`,
    { method: 'PATCH', body: JSON.stringify(body) },
  )

export const disconnectOrgVectorDb = (orgId, catalogId) =>
  requestJson(
    `/api/organizations/${encodeURIComponent(orgId)}/vector-db/${encodeURIComponent(catalogId)}`,
    { method: 'DELETE' },
  )

export const DB_TYPE_LABELS = {
  pgvector: 'PostgreSQL (pgvector)',
  chroma: 'Chroma (HTTP)',
  qdrant: 'Qdrant',
}
