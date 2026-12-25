/** Metadata and field schemas for all 5 Wave 4 enterprise connector types. */

export const CONNECTOR_SCHEMAS = {
  google_drive: {
    type: 'google_drive',
    label: 'Google Drive',
    badgeClass: 'bg-emerald-50 text-emerald-700 border-emerald-200',
    description: 'Sync Google Docs, Sheets, Slides, and files with Drive permission ACLs.',
    configFields: [
      { key: 'folder_id', label: 'Folder ID (optional)', placeholder: '1A2B3C4D5E...', type: 'text' },
      { key: 'max_files', label: 'Max files per sync', placeholder: '200', type: 'number', defaultValue: 200 },
    ],
    credentialFields: [
      { key: 'access_token', label: 'OAuth Access Token', placeholder: 'ya29....', requiredOnCreate: true },
    ],
  },
  notion: {
    type: 'notion',
    label: 'Notion',
    badgeClass: 'bg-slate-100 text-slate-800 border-slate-300',
    description: 'Sync Notion pages and nested block trees cleanly to Markdown.',
    configFields: [
      { key: 'query', label: 'Search filter (optional)', placeholder: 'Engineering', type: 'text' },
      { key: 'max_pages', label: 'Max pages per sync', placeholder: '100', type: 'number', defaultValue: 100 },
    ],
    credentialFields: [
      { key: 'api_key', label: 'Integration API Key', placeholder: 'secret_...', requiredOnCreate: true },
    ],
  },
  slack: {
    type: 'slack',
    label: 'Slack',
    badgeClass: 'bg-purple-50 text-purple-700 border-purple-200',
    description: 'Sync public & private channels, thread replies, and private-channel member ACLs.',
    configFields: [
      {
        key: 'channel_ids',
        label: 'Channel IDs (comma-separated, optional)',
        placeholder: 'C01234567, C09876543',
        type: 'csv',
      },
    ],
    credentialFields: [
      { key: 'bot_token', label: 'Bot User OAuth Token', placeholder: 'xoxb-...', requiredOnCreate: true },
    ],
  },
  github: {
    type: 'github',
    label: 'GitHub',
    badgeClass: 'bg-indigo-50 text-indigo-700 border-indigo-200',
    description: 'Sync repository docs, source files, commit diffs, issues, and private collaborator ACLs.',
    configFields: [
      { key: 'owner', label: 'Repository Owner', placeholder: 'acme-corp', type: 'text', required: true },
      { key: 'repo', label: 'Repository Name', placeholder: 'knowledge-base', type: 'text', required: true },
      { key: 'branch', label: 'Branch', placeholder: 'main', type: 'text', defaultValue: 'main' },
      { key: 'include_paths', label: 'Include Paths (comma-separated, optional)', placeholder: 'docs/, guides/', type: 'csv' },
      { key: 'include_issues', label: 'Include Issues', type: 'checkbox', defaultValue: true },
    ],
    credentialFields: [
      { key: 'token', label: 'Personal Access Token (optional for public repos)', placeholder: 'ghp_...', requiredOnCreate: false },
    ],
  },
  web_crawler: {
    type: 'web_crawler',
    label: 'Web Crawler',
    badgeClass: 'bg-sky-50 text-sky-700 border-sky-200',
    description: 'SSRF-hardened web & sitemap crawler with robots.txt support and ETag incremental dedup.',
    configFields: [
      { key: 'start_url', label: 'Start URL', placeholder: 'https://docs.example.com/', type: 'url', required: true },
      { key: 'allowed_prefix', label: 'Allowed URL Prefix (optional)', placeholder: 'https://docs.example.com/guide', type: 'url' },
      { key: 'max_pages', label: 'Max Pages', placeholder: '50', type: 'number', defaultValue: 50 },
      { key: 'max_depth', label: 'Max Depth', placeholder: '2', type: 'number', defaultValue: 2 },
      { key: 'respect_robots', label: 'Respect robots.txt', type: 'checkbox', defaultValue: true },
    ],
    credentialFields: [],
  },
}

export const CONNECTOR_TYPE_LIST = Object.values(CONNECTOR_SCHEMAS)

export const getConnectorSchema = (type) =>
  CONNECTOR_SCHEMAS[type] || {
    type,
    label: type,
    badgeClass: 'bg-slate-100 text-slate-700 border-slate-200',
    description: '',
    configFields: [],
    credentialFields: [],
  }
