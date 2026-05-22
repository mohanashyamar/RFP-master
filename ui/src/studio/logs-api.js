import { request } from './api'

export const getRetrievalAudit = (limit = 100) =>
  request(`/api/logs/audit?limit=${encodeURIComponent(String(limit))}`)
