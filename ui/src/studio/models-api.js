import { request } from './api'

export const listLocalModels = () => request('/api/models/local')
