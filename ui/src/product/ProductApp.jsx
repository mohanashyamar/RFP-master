import { InferenceStackProvider } from '../context/InferenceStackContext'
import RagStudio from '../pages/studio/RagStudio'
import LogPanel from '../components/LogPanel'
import { STUDIO_SUBTITLE, STUDIO_TITLE } from '../studio/copy'

export default function ProductApp() {
  return (
    <InferenceStackProvider>
      <div className="min-h-screen bg-slate-50 font-sans">
        <header className="bg-white border-b border-slate-200 sticky top-0 z-20">
          <div className="max-w-4xl mx-auto px-6 py-4 flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg flex items-center justify-center flex-shrink-0 bg-indigo-600">
              <svg className="w-4 h-4 text-white" fill="none" viewBox="0 0 24 24" stroke="currentColor" strokeWidth={2}>
                <path strokeLinecap="round" strokeLinejoin="round" d="M9 12h6m-6 4h6m2 5H7a2 2 0 01-2-2V5a2 2 0 012-2h5.586a1 1 0 01.707.293l5.414 5.414a1 1 0 01.293.707V19a2 2 0 01-2 2z" />
              </svg>
            </div>
            <div>
              <h1 className="text-base font-semibold text-slate-900 leading-tight">{STUDIO_TITLE}</h1>
              <p className="text-xs text-slate-500">{STUDIO_SUBTITLE}</p>
            </div>
          </div>
        </header>
        <main className="max-w-4xl mx-auto px-6 py-8">
          <RagStudio />
        </main>
        <LogPanel />
      </div>
    </InferenceStackProvider>
  )
}
