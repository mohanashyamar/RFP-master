import { useState } from 'react'
import { NAV } from '../../studio/copy'
import { ModelCatalogList } from '../../components/models/ModelCatalogList'

const TABS = [
  { id: 'embedding', label: 'Embedding' },
  { id: 'rerank', label: 'Reranker' },
  { id: 'chat', label: 'Chat' },
]

export const VendorModelCatalog = () => {
  const [activeTab, setActiveTab] = useState('embedding')
  return (
    <div className="space-y-6 max-w-4xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">{NAV.modelCatalog}</h1>
        <p className="text-sm text-slate-600 mt-1">
          Models available to organizations on this deployment. Install on-server weights for
          embedding and reranking; chat models are selected when configuring generation.
        </p>
      </div>
      <nav className="flex flex-wrap gap-2" aria-label="Model roles">
        {TABS.map((tab) => (
          <button
            key={tab.id}
            type="button"
            onClick={() => setActiveTab(tab.id)}
            className={`px-3 py-1.5 text-sm rounded-lg ${
              activeTab === tab.id
                ? 'bg-indigo-600 text-white'
                : 'bg-slate-200 text-slate-700 hover:bg-slate-300'
            }`}
          >
            {tab.label}
          </button>
        ))}
      </nav>
      <ModelCatalogList role={activeTab} allowDownload={activeTab !== 'chat'} />
    </div>
  )
}
