import { request } from './api'

export const listPromptTemplates = () => request('/api/prompt-templates')

export const getPromptTemplate = (templateId) =>
  request(`/api/prompt-templates/${encodeURIComponent(templateId)}`)

export const savePromptTemplate = (body) =>
  request('/api/prompt-templates', { method: 'POST', body: JSON.stringify(body) })

export const deletePromptTemplate = (templateId) =>
  request(`/api/prompt-templates/${encodeURIComponent(templateId)}`, { method: 'DELETE' })
