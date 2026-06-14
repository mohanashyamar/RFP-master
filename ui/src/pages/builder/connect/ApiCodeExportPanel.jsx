import PropTypes from 'prop-types'
import { useCallback, useMemo, useState } from 'react'

const trimTrailingSlash = (value = '') => (value.endsWith('/') ? value.slice(0, -1) : value)

const browserOrigin = () => {
  const origin = globalThis.location?.origin
  return typeof origin === 'string' && origin.length > 0 ? origin : 'http://localhost:8000'
}

const buildSnippets = (projectId, orgId) => {
  const origin = trimTrailingSlash(browserOrigin())
  const path = `/api/projects/${encodeURIComponent(projectId)}/generate/stream`
  const url = `${origin}${path}`
  const body = { question: 'your question', max_results: 5 }
  const bodyJson = JSON.stringify(body)
  const orgHeader = orgId ? `  -H "X-Org-Id: ${orgId}" \\\n` : ''

  const curl = [
    `curl -X POST "${url}" \\`,
    '  -H "Content-Type: application/json" \\',
    orgHeader.trimEnd().length ? orgHeader : '',
    `  -d '${bodyJson}'`,
  ]
    .filter(Boolean)
    .join('\n')

  const python = [
    'import requests',
    '',
    `url = "${url}"`,
    'headers = {',
    '    "Content-Type": "application/json",',
    orgId ? `    "X-Org-Id": "${orgId}",` : '',
    '}',
    `payload = ${bodyJson}`,
    '',
    'response = requests.post(url, headers=headers, json=payload, stream=True)',
    'for line in response.iter_lines():',
    '    if line:',
    '        print(line.decode("utf-8"))',
  ]
    .filter((line) => line !== '')
    .join('\n')

  const javascript = [
    `const url = "${url}";`,
    `const payload = ${bodyJson};`,
    'const headers = {',
    '  "Content-Type": "application/json",',
    orgId ? `  "X-Org-Id": "${orgId}",` : '',
    '};',
    '',
    'const response = await fetch(url, {',
    '  method: "POST",',
    '  headers,',
    '  body: JSON.stringify(payload),',
    '});',
    '',
    'const reader = response.body.getReader();',
    'const decoder = new TextDecoder();',
    'while (true) {',
    '  const { value, done } = await reader.read();',
    '  if (done) break;',
    '  process.stdout.write(decoder.decode(value));',
    '}',
  ]
    .filter((line) => line !== '')
    .join('\n')

  return { curl, python, javascript }
}

const TABS = [
  { id: 'curl', label: 'curl' },
  { id: 'python', label: 'Python' },
  { id: 'javascript', label: 'JavaScript' },
]

export function ApiCodeExportPanel({ projectId, orgId }) {
  const [activeTab, setActiveTab] = useState('curl')
  const snippets = useMemo(
    () => (projectId ? buildSnippets(projectId, orgId) : null),
    [projectId, orgId],
  )

  const activeSnippet = snippets ? snippets[activeTab] : ''

  const handleCopy = useCallback(() => {
    if (activeSnippet) navigator.clipboard.writeText(activeSnippet)
  }, [activeSnippet])

  if (!projectId) return null

  return (
    <div className="space-y-2 border border-slate-200 rounded-lg p-3 bg-slate-50">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h4 className="text-sm font-semibold text-slate-900">API access</h4>
        <div className="flex gap-1">
          {TABS.map((tab) => (
            <button
              key={tab.id}
              type="button"
              onClick={() => setActiveTab(tab.id)}
              className={`px-2 py-0.5 text-xs rounded border ${
                activeTab === tab.id
                  ? 'bg-indigo-600 text-white border-indigo-600'
                  : 'bg-white text-slate-600 border-slate-300 hover:bg-slate-100'
              }`}
            >
              {tab.label}
            </button>
          ))}
        </div>
      </div>
      <p className="text-xs text-slate-600">
        Stream answers from this library via the generate API (same endpoint as the playground).
      </p>
      <pre className="text-xs bg-slate-900 text-slate-100 p-3 rounded-lg overflow-x-auto max-h-40">
        {activeSnippet}
      </pre>
      <button type="button" onClick={handleCopy} className="text-sm text-indigo-600 hover:underline">
        Copy snippet
      </button>
    </div>
  )
}

ApiCodeExportPanel.propTypes = {
  projectId: PropTypes.string,
  orgId: PropTypes.string,
}
