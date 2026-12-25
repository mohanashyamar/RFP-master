/** Nexus RAG Platform — user-facing strings (no framework jargon). */

export { APP_NAME as STUDIO_TITLE } from '../lib/product-brand'
export const STUDIO_SUBTITLE = 'Build a knowledge base in your environment'

/** Product navigation labels (single source of truth). */
export const NAV = {
  home: 'Home',
  vendorHome: 'Tenants',
  modelCatalog: 'Model catalog',
  vectorDbCatalog: 'Vector databases',
  platformSettings: 'Platform settings',
  auditLog: 'Audit log',
  logs: 'Logs',
  organization: 'Organization',
  libraries: 'Libraries',
  documents: 'Documents',
  allDocuments: 'All documents',
  search: 'Search',
  ask: 'Ask',
  evaluations: 'Evaluations',
  connectors: 'Connectors',
  connection: 'Connection',
  assistants: 'Assistants & API',
  settings: 'Settings',
  membersRoles: 'Members & roles',
  securitySso: 'Security & SSO',
  modelsRetrieval: 'Models & retrieval',
  ingestConnectors: 'Ingest & connectors',
  audit: 'Audit',
  guidedSetup: 'Guided setup',
  groupAsk: 'Ask',
  groupKnowledge: 'Knowledge',
  groupConnect: 'Connect',
  groupPlatform: 'Platform',
  groupCatalog: 'Catalog',
  groupContent: 'Content',
  groupAdmin: 'Admin',
  groupVendor: 'Admin',
  libraryDocuments: 'Documents',
  libraryDesign: 'Pipeline',
  libraryPipeline: 'Pipeline',
  libraryConnect: 'Test & connect',
  orgStructure: 'Structure',
  orgInfrastructure: 'Organization defaults',
  manageStructure: 'Manage in Organization',
  settingsServerScope: 'Affects all organizations on this server.',
  settingsOrgScope: 'Affects the active organization only.',
}

export const LIBRARY_TABS = [
  { id: 'documents', label: NAV.libraryDocuments, path: 'documents' },
  { id: 'design', label: NAV.libraryDesign, path: 'design' },
  { id: 'connect', label: NAV.libraryConnect, path: 'connect' },
]

export const ORG_TABS = [
  { id: 'structure', label: NAV.orgStructure, path: 'structure' },
  { id: 'infrastructure', label: NAV.orgInfrastructure, path: 'infrastructure' },
]

export const STEPS = [
  { id: 1, label: 'Name' },
  { id: 2, label: 'Structure' },
  { id: 3, label: 'Database' },
  { id: 4, label: 'Files' },
  { id: 5, label: 'Quality' },
  { id: 6, label: 'Try & connect' },
]

export const COPY = {
  step1Title: 'Name your organization',
  step1Hint: 'This label appears at the top of your structure tree.',
  structureTitle: 'Organization structure',
  structureHint:
    'Build divisions, teams, and libraries. Each library is its own searchable set of documents.',
  structureEmptyCta: 'Add your first library under a team to start uploading documents.',
  structureDeleteConfirm:
    'Removing a library takes it out of the tree. You can permanently delete files in the next step.',
  step2Title: 'Where to store your knowledge base',
  step2Hint: 'Data stays on this server in your environment.',
  step2Path: 'Storage location',
  step2StorageLocal: 'Store on this server (recommended)',
  step2StorageCustom: 'Custom folder (IT)',
  step3Title: 'Your files',
  step3Hint: 'Select file types and upload documents to index.',
  step3Prose:
    'Documents are split into sections for search; answers use the full section context when a match is found.',
  step3Tabular: 'Spreadsheets: one row = one searchable entry',
  step3Incremental:
    'Re-upload changed files to update only modified passages. Use Rebuild from scratch to wipe and recreate the entire index.',
  documentLabelsTitle: 'Document labels (optional)',
  documentLabelsHint:
    'Applied to every indexed passage. Use the same values when narrowing search on the Try step.',
  enrichToggleLabel: 'Enrich documents with AI labels',
  enrichToggleDisabled: 'Configure an LLM provider in IT settings to enable enrichment.',
  folderSyncTitle: 'Sync from server folder',
  folderSyncHint: 'Copy files from an allowed folder on this server into staging, then index.',
  folderSyncCta: 'Sync and index',
  narrowSearchTitle: 'Narrow search',
  narrowSearchHint: 'Filter by file or labels set at index time.',
  narrowSearchEmptyTags:
    'Filters are active but no document labels were set at index time. Add labels on the Files step and re-index.',
  lastIndexedLabel: 'Last indexed',
  step4Title: 'Models',
  step4Hint: 'Choose embedding and reranker models independently. Chunk size controls how documents are split for indexing.',
  step4Faq: 'Your files are stored in a search index built with the indexing model you chose. Search uses that index plus an optional reranking step on the same text.',
  step5Title: 'Try it & connect',
  step5Hint: 'Test a question, then connect your assistant.',
  rebuildCta: 'Rebuild knowledge base',
  applyCta: 'Save & apply',
  testSearch: 'Test search',
  pipelineSettingsTitle: 'Pipeline settings',
  pipelineSettingsHint:
    'Fixed steps for every library. Leave options blank to use organization defaults.',
  orgDefaultsHint:
    'Defaults for new libraries in this organization (storage, models, credentials).',
  saveSettings: 'Save',
  resetToDefault: 'Reset to default',
}

export const POST_SAVE_HINT_COPY = {
  ready: 'Settings are active.',
  warm_restart: 'Settings saved. This library was running in memory — use Stop then Start on Documents if search still looks stale.',
  reindex_recommended:
    'Settings are active. Re-index when convenient so passages match the new indexing model.',
  reindex_required:
    'Settings are active. Re-index documents on the Documents tab before ingest matches these settings.',
  model_server_reload:
    'Settings are active. The inference server must load the selected model (ops may need to update the model container).',
}

export const CORPUS_TAG_FIELDS = [
  { key: 'team', label: 'Team' },
  { key: 'doc_year', label: 'Year' },
  { key: 'corpus_type', label: 'Category' },
  { key: 'business_unit', label: 'Business unit' },
]

export const FILE_GROUPS = [
  { id: 'documents', label: 'Documents', extensions: ['pdf', 'docx', 'pptx', 'txt', 'md', 'html'] },
  { id: 'spreadsheets', label: 'Spreadsheets', extensions: ['xlsx', 'xls', 'csv'] },
]
