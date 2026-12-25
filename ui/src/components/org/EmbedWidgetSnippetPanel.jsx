import { useMemo, useState } from 'react'
import PropTypes from 'prop-types'
import { CopyButton } from '../CopyButton'

export const EmbedWidgetSnippetPanel = ({ orgId, projectIds = [], apiOrigin = '' }) => {
  const defaultModel = projectIds.length > 0 ? `rag:${projectIds[0]}` : 'default'
  const [selectedModel, setSelectedModel] = useState(defaultModel)
  const [theme, setTheme] = useState('auto')
  const [position, setPosition] = useState('bottom-right')
  const [title, setTitle] = useState('Knowledge Assistant')

  const baseUrl = useMemo(() => {
    const cleaned = (apiOrigin || '').replace(/\/+$/, '')
    return cleaned || 'https://your-rag-studio-host'
  }, [apiOrigin])

  const effectiveModel = useMemo(() => {
    if (projectIds.length === 0) return 'default'
    const valid = projectIds.map((pid) => `rag:${pid}`)
    return valid.includes(selectedModel) ? selectedModel : valid[0]
  }, [projectIds, selectedModel])

  const openAiPythonSnippet = useMemo(
    () =>
      [
        'from openai import OpenAI',
        '',
        'client = OpenAI(',
        `    base_url="${baseUrl}/v1",`,
        '    api_key="YOUR_ORG_API_KEY",',
        ')',
        'response = client.chat.completions.create(',
        `    model="${effectiveModel}",`,
        '    messages=[{"role": "user", "content": "Summarize our security policy"}],',
        ')',
        'print(response.choices[0].message.content)',
      ].join('\n'),
    [baseUrl, effectiveModel],
  )

  const widgetSnippet = useMemo(
    () =>
      [
        '<script',
        `  src="${baseUrl}/widget/rag-widget.js"`,
        `  data-api-base="${baseUrl}"`,
        '  data-api-key="YOUR_ORG_API_KEY"',
        `  data-model="${effectiveModel}"`,
        `  data-title="${title.replaceAll('"', '')}"`,
        `  data-theme="${theme}"`,
        `  data-position="${position}"`,
        '></script>',
      ].join('\n'),
    [baseUrl, effectiveModel, title, theme, position],
  )

  if (!orgId) return null

  return (
    <div className="space-y-3 pt-2 border-t border-slate-100">
      <p className="text-[10px] font-semibold text-slate-500 uppercase">
        OpenAI-Compatible API &amp; Embeddable Widget
      </p>

      <div className="grid grid-cols-1 sm:grid-cols-3 gap-2 text-xs">
        <label className="flex flex-col gap-1">
          <span className="text-[11px] text-slate-500">Model</span>
          <select
            className="border border-slate-200 rounded-md px-2 py-1 text-xs bg-white text-slate-800"
            value={effectiveModel}
            onChange={(e) => setSelectedModel(e.target.value)}
          >
            {projectIds.length > 0 ? (
              projectIds.map((pid) => (
                <option key={pid} value={`rag:${pid}`}>
                  rag:{pid}
                </option>
              ))
            ) : (
              <option value="default">default</option>
            )}
          </select>
        </label>

        <label className="flex flex-col gap-1">
          <span className="text-[11px] text-slate-500">Widget Theme</span>
          <select
            className="border border-slate-200 rounded-md px-2 py-1 text-xs bg-white text-slate-800"
            value={theme}
            onChange={(e) => setTheme(e.target.value)}
          >
            <option value="auto">auto</option>
            <option value="light">light</option>
            <option value="dark">dark</option>
          </select>
        </label>

        <label className="flex flex-col gap-1">
          <span className="text-[11px] text-slate-500">Position</span>
          <select
            className="border border-slate-200 rounded-md px-2 py-1 text-xs bg-white text-slate-800"
            value={position}
            onChange={(e) => setPosition(e.target.value)}
          >
            <option value="bottom-right">bottom-right</option>
            <option value="bottom-left">bottom-left</option>
          </select>
        </label>
      </div>

      <label className="flex flex-col gap-1 text-xs">
        <span className="text-[11px] text-slate-500">Widget Title</span>
        <input
          type="text"
          className="border border-slate-200 rounded-md px-2 py-1 text-xs bg-white text-slate-800"
          value={title}
          onChange={(e) => setTitle(e.target.value)}
          maxLength={64}
        />
      </label>

      <div className="space-y-1">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-medium text-slate-500">
            OpenAI SDK ({baseUrl}/v1/chat/completions)
          </span>
          <CopyButton text={openAiPythonSnippet} label="Copy Python" />
        </div>
        <pre className="text-[10px] bg-slate-900 text-slate-100 p-2 rounded-lg overflow-x-auto max-h-44">
          {openAiPythonSnippet}
        </pre>
      </div>

      <div className="space-y-1">
        <div className="flex items-center justify-between gap-2">
          <span className="text-xs font-medium text-slate-500">Embeddable Shadow-DOM Widget</span>
          <CopyButton text={widgetSnippet} label="Copy HTML" />
        </div>
        <pre className="text-[10px] bg-slate-900 text-slate-100 p-2 rounded-lg overflow-x-auto max-h-44">
          {widgetSnippet}
        </pre>
      </div>
    </div>
  )
}

EmbedWidgetSnippetPanel.propTypes = {
  orgId: PropTypes.string,
  projectIds: PropTypes.arrayOf(PropTypes.string),
  apiOrigin: PropTypes.string,
}
