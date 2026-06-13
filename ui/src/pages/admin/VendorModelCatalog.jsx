import { useState } from 'react'
import { useQueryClient } from '@tanstack/react-query'
import { NAV } from '../../studio/copy'
import { VendorModelDiscover } from '../../components/models/VendorModelDiscover'
import { VendorModelManage } from '../../components/models/VendorModelManage'
import { VendorOnlineLlmDiscover } from '../../components/models/VendorOnlineLlmDiscover'
import { VendorOnlineLlmPanel } from '../../components/models/VendorOnlineLlmPanel'

const TOP_TABS = [
  { id: 'discover', label: 'Discover' },
  { id: 'manage', label: 'Manage' },
  { id: 'online-llm', label: 'Online LLMs' },
]

const DISCOVER_CLASSES = [
  { id: 'offline_embedding', label: 'Embedding' },
  { id: 'offline_reranking', label: 'Reranker' },
]

export const VendorModelCatalog = () => {
  const queryClient = useQueryClient()
  const [activeTab, setActiveTab] = useState('manage')
  const [discoverClass, setDiscoverClass] = useState('offline_embedding')

  const handleProvisioned = () => {
    queryClient.invalidateQueries({ queryKey: ['admin-model-catalog'] })
    setActiveTab('manage')
  }

  return (
    <div className="space-y-6 max-w-5xl">
      <div>
        <h1 className="text-xl font-semibold text-slate-900">{NAV.modelCatalog}</h1>
        <p className="text-sm text-slate-600 mt-1">
          Discover local models from Hugging Face, activate or deactivate catalog entries (including
          Jina and Cohere cloud APIs), and register online LLMs for this deployment.
        </p>
      </div>
      <nav className="flex flex-wrap gap-2" aria-label="Model catalog sections">
        {TOP_TABS.map((tab) => (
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
      {activeTab === 'discover' && (
        <div className="space-y-4">
          <nav className="flex flex-wrap gap-2" aria-label="Discover model class">
            {DISCOVER_CLASSES.map((item) => (
              <button
                key={item.id}
                type="button"
                onClick={() => setDiscoverClass(item.id)}
                className={`px-3 py-1 text-xs rounded-md ${
                  discoverClass === item.id
                    ? 'bg-slate-800 text-white'
                    : 'bg-slate-100 text-slate-700 hover:bg-slate-200'
                }`}
              >
                {item.label}
              </button>
            ))}
          </nav>
          <VendorModelDiscover modelClass={discoverClass} onProvisioned={handleProvisioned} />
        </div>
      )}
      {activeTab === 'manage' && <VendorModelManage />}
      {activeTab === 'online-llm' && (
        <div className="space-y-8">
          <section className="space-y-3">
            <h2 className="text-sm font-semibold text-slate-900">Discover from provider</h2>
            <VendorOnlineLlmDiscover onProvisioned={handleProvisioned} />
          </section>
          <section className="space-y-3 border-t border-slate-200 pt-6">
            <h2 className="text-sm font-semibold text-slate-900">Register manually</h2>
            <VendorOnlineLlmPanel onProvisioned={handleProvisioned} />
          </section>
        </div>
      )}
    </div>
  )
}
