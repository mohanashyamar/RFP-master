import PropTypes from 'prop-types'
import { useEffect, useState } from 'react'
import { FILE_GROUPS } from '../../../studio/copy'
import { formatModelDropdownLabel } from '../../../studio/model-catalog-api'
import { getPipelineFieldSchema } from '../../../studio/builder-api'
import { ConnectPanel } from '../connect/ConnectPanel'
import { GeneratorPanel } from '../generator/GeneratorPanel'
import { getInspectorBlockId, getOptionalBlockDef } from './pipeline-extension-blocks'
import { BlockSchemaFields } from './BlockSchemaFields'

const DEFAULT_ALLOWED_EXTENSIONS = FILE_GROUPS.flatMap((g) => g.extensions)

const findCatalogModel = (models, modelId) => {
  if (!modelId) return null
  return models.find((m) => m.id === modelId) || null
}

const cloudProviderForModel = (models, modelId) => findCatalogModel(models, modelId)?.provider || null

export const PipelineBlockInspector = ({
  selectedBlockId,
  projectId,
  blocks,
  overrides,
  offlineModels,
  design,
  setDesign,
  updateBlock,
  busy,
  llmConfigured,
}) => {
  const [schemaBlocks, setSchemaBlocks] = useState({})

  useEffect(() => {
    getPipelineFieldSchema()
      .then((res) => setSchemaBlocks(res.blocks || {}))
      .catch(() => setSchemaBlocks({}))
  }, [])

  if (!selectedBlockId) {
    return (
      <div className="p-4 text-sm text-slate-500">
        Select a pipeline block on the canvas to configure it.
      </div>
    )
  }

  const optionalDef = getOptionalBlockDef(selectedBlockId)
  const inspectorBlockId = getInspectorBlockId(selectedBlockId)

  return (
    <div className="p-4 text-sm space-y-3">
      <h3 className="font-medium text-slate-900">
        {optionalDef ? `${optionalDef.label} settings` : 'Block settings'}
      </h3>
      {optionalDef && (
        <p className="text-xs text-slate-500">
          Configures the {optionalDef.parentBlock} block when this extension is on the pipeline path.
        </p>
      )}
      {inspectorBlockId === 'ingest' && (
        <div className="space-y-3">
          <BlockSchemaFields
            blockId="ingest"
            blockData={blocks.ingest}
            schemaBlocks={schemaBlocks}
            disabled={busy}
            llmConfigured={llmConfigured}
            onPatch={(patch) => updateBlock('ingest', patch)}
          />
          <p className="text-xs text-slate-500">
            Allowed extensions at index time:{' '}
            {DEFAULT_ALLOWED_EXTENSIONS.map((ext) => `.${ext}`).join(', ')}.
          </p>
        </div>
      )}
      {inspectorBlockId === 'chunk' && (
        <BlockSchemaFields
          blockId="chunk"
          blockData={blocks.chunk}
          schemaBlocks={schemaBlocks}
          disabled={busy}
          llmConfigured={llmConfigured}
          onPatch={(patch) => updateBlock('chunk', patch)}
        />
      )}
      {inspectorBlockId === 'retrieve' && (
        <BlockSchemaFields
          blockId="retrieve"
          blockData={blocks.retrieve}
          schemaBlocks={schemaBlocks}
          disabled={busy}
          llmConfigured={llmConfigured}
          onPatch={(patch) => updateBlock('retrieve', patch)}
        />
      )}
      {inspectorBlockId === 'generator' && projectId && (
        <>
          <BlockSchemaFields
            blockId="generator"
            blockData={blocks.generator}
            schemaBlocks={schemaBlocks}
            disabled={busy}
            llmConfigured={llmConfigured}
            onPatch={(patch) => updateBlock('generator', patch)}
          />
          <GeneratorPanel
            projectId={projectId}
            blocks={blocks}
            setDesign={setDesign}
            design={design}
            hideContextProfile
          />
        </>
      )}
      {inspectorBlockId === 'connect' && (
        <>
          <BlockSchemaFields
            blockId="connect"
            blockData={blocks.connect || {}}
            schemaBlocks={schemaBlocks}
            disabled={busy}
            llmConfigured={llmConfigured}
            onPatch={(patch) => updateBlock('connect', patch)}
          />
          <ConnectPanel
            projectId={projectId}
            connectBlock={blocks.connect || {}}
            disabled={busy}
            hideMcpToggle
            onChange={(next) => updateBlock('connect', next)}
          />
        </>
      )}
      <h3 className="font-medium text-slate-900 pt-2">Model overrides</h3>
      {[
        ['jina_cloud', overrides.embedding?.model_id, offlineModels.embedding],
        ['jina_cloud', overrides.rerank?.model_id, offlineModels.rerank],
        ['cohere_cloud', overrides.embedding?.model_id, offlineModels.embedding],
        ['cohere_cloud', overrides.rerank?.model_id, offlineModels.rerank],
      ].map(([provider, modelId, models]) => {
        const model = findCatalogModel(models, modelId)
        if (!model?.needs_connection || cloudProviderForModel(models, modelId) !== provider) return null
        const label = provider === 'cohere_cloud' ? 'Cohere' : 'Jina'
        return (
          <p
            key={`${provider}-${modelId}`}
            className="text-xs text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2"
          >
            {formatModelDropdownLabel(model)} requires an organization {label} API key.
          </p>
        )
      })}
      <label className="block">
        <span className="block">Embedding override</span>
        <select
          className="mt-1 w-full border rounded px-2 py-1"
          disabled={busy}
          value={overrides.embedding?.model_id || ''}
          onChange={(e) =>
            setDesign((d) => ({
              ...d,
              overrides: {
                ...d.overrides,
                embedding: e.target.value
                  ? { model_id: e.target.value, source: 'offline_catalog' }
                  : null,
              },
            }))
          }
        >
          <option value="">Use organization default</option>
          {offlineModels.embedding.map((m) => (
            <option key={m.id} value={m.id}>{formatModelDropdownLabel(m)}</option>
          ))}
        </select>
      </label>
      <label className="block">
        <span className="block">Rerank override</span>
        <select
          className="mt-1 w-full border rounded px-2 py-1"
          disabled={busy}
          value={overrides.rerank?.model_id || ''}
          onChange={(e) =>
            setDesign((d) => ({
              ...d,
              overrides: {
                ...d.overrides,
                rerank: e.target.value
                  ? { model_id: e.target.value, source: 'offline_catalog' }
                  : null,
              },
            }))
          }
        >
          <option value="">Use organization default</option>
          {offlineModels.rerank.map((m) => (
            <option key={m.id} value={m.id}>{formatModelDropdownLabel(m)}</option>
          ))}
        </select>
      </label>
    </div>
  )
}

PipelineBlockInspector.propTypes = {
  selectedBlockId: PropTypes.string,
  projectId: PropTypes.string,
  blocks: PropTypes.object,
  overrides: PropTypes.object,
  offlineModels: PropTypes.object,
  design: PropTypes.object,
  setDesign: PropTypes.func.isRequired,
  updateBlock: PropTypes.func.isRequired,
  busy: PropTypes.bool,
  llmConfigured: PropTypes.bool,
}
