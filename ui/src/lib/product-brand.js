/** User-facing product name. Override at build time with VITE_APP_NAME. */

const configured = String(import.meta.env?.VITE_APP_NAME ?? '').trim()

export const APP_NAME = configured || 'Nexus RAG Platform'
