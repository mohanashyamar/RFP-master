import { useState, useEffect, useRef } from 'react'
import { InferenceStackProvider, useInferenceStack } from '../context/InferenceStackContext'
import { SETTINGS_NAV_EVENT } from '../pages/settings/settings-navigation'
import { TestingModeShell } from '../pages/layout/TestingModeShell'
import { BenchModeShell } from '../pages/layout/BenchModeShell'
import { BENCH_TABS, CLOUD_BENCH_TABS } from '../app-tabs'
import Dashboard from '../pages/Dashboard'
import CloudTestingDashboard from '../pages/CloudTestingDashboard'
import Settings from '../pages/Settings'
import Search from '../pages/Search'
import KnowledgeBase from '../pages/KnowledgeBase'
import Benchmark from '../pages/Benchmark'
import { BenchModelLab } from '../pages/bench/BenchModelLab'
import LogPanel from '../components/LogPanel'

const PRODUCT_UI_PORT = import.meta.env.VITE_PRODUCT_UI_PORT ?? '3000'
const PRODUCT_UI_URL = `http://127.0.0.1:${PRODUCT_UI_PORT}`

function TabBar({ tabs, tab, onTabClick, cloudActive }) {
  const activeClass = cloudActive
    ? 'border-sky-600 text-sky-700'
    : 'border-indigo-600 text-indigo-600'
  return (
    <div className="max-w-4xl mx-auto px-6 flex gap-1 flex-wrap">
      {tabs.map(t => (
        <button
          key={t.id}
          type="button"
          onClick={() => onTabClick(t.id)}
          className={`px-4 py-2.5 text-sm font-medium border-b-2 transition-colors ${
            tab === t.id ? activeClass : 'border-transparent text-slate-500 hover:text-slate-800'
          }`}
        >
          {t.label}
        </button>
      ))}
    </div>
  )
}

function BenchAppContent() {
  const { isCloudStack, loading, cfg } = useInferenceStack()
  const [tab, setTab] = useState('settings')
  const userPickedTab = useRef(false)

  useEffect(() => {
    const onNav = () => {
      userPickedTab.current = true
      setTab('settings')
    }
    window.addEventListener(SETTINGS_NAV_EVENT, onNav)
    return () => window.removeEventListener(SETTINGS_NAV_EVENT, onNav)
  }, [])

  useEffect(() => {
    if (loading) return
    if (userPickedTab.current) return
    userPickedTab.current = true
    if (isCloudStack) setTab('search')
    else setTab('dashboard')
  }, [loading, isCloudStack])

  const tabs = isCloudStack ? CLOUD_BENCH_TABS : BENCH_TABS

  const handleTabChange = (id) => {
    userPickedTab.current = true
    setTab(id)
  }

  const rootClass = isCloudStack
    ? 'min-h-screen bg-sky-50/40 font-sans'
    : 'min-h-screen bg-slate-50 font-sans'
  const headerClass = isCloudStack
    ? 'bg-white border-b border-sky-200 sticky top-0 z-20'
    : 'bg-white border-b border-slate-200 sticky top-0 z-20'

  const tabBar = (
    <TabBar tabs={tabs} tab={tab} onTabClick={handleTabChange} cloudActive={isCloudStack} />
  )

  return (
    <div className={rootClass}>
      <header className={headerClass}>
        <BenchModeShell isCloudStack={isCloudStack}>
          <div className="max-w-4xl mx-auto px-6 py-4 flex items-center gap-3 flex-wrap">
            <div className={`w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 ${
              isCloudStack ? 'bg-sky-600' : 'bg-slate-600'
            }`}>
            <svg className="w-4 h-4 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
              <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
            </svg>
          </div>
          <div>
            <h1 className="text-base font-semibold text-slate-900 leading-tight">Optimization bench</h1>
            <p className={`text-xs ${isCloudStack ? 'text-sky-600' : 'text-slate-500'}`}>
              {isCloudStack
                ? 'Cloud testing workspace'
                : 'Internal — retrieval tuning & benchmarks'}
            </p>
          </div>
          <a
            href={PRODUCT_UI_URL}
            className="text-xs font-medium text-indigo-600 hover:text-indigo-800 underline underline-offset-2"
          >
            ← RAG Studio (product)
          </a>
        </div>
          {!loading && (
            isCloudStack && cfg && Object.keys(cfg).length > 0 ? (
              <TestingModeShell cfg={cfg} onExitToLocal={() => handleTabChange('settings')}>
                {tabBar}
              </TestingModeShell>
            ) : (
              tabBar
            )
          )}
        </BenchModeShell>
      </header>

      <main className="max-w-4xl mx-auto px-6 py-8">
        {tab === 'settings' && <Settings />}
        {(tab === 'playground' || tab === 'kb') && <KnowledgeBase playgroundMode />}
        {tab === 'modellab' && <BenchModelLab />}
        {tab === 'search' && <Search playgroundMode />}
        {tab === 'benchmark' && <Benchmark />}
        {tab === 'dashboard' && (
          isCloudStack
            ? <CloudTestingDashboard onNavigate={handleTabChange} />
            : <Dashboard playgroundMode />
        )}
      </main>

      <LogPanel />
    </div>
  )
}

export default function BenchApp() {
  return (
    <InferenceStackProvider>
      <BenchAppContent />
    </InferenceStackProvider>
  )
}
