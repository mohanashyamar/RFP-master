import { useOutletContext, useParams } from 'react-router-dom'
import { LibraryBuilder } from './LibraryBuilder'
import { LibraryConnectTab } from './LibraryConnectTab'
import LibraryOperate from './LibraryOperate'
import TemplatesPage from '../TemplatesPage'

export const LibraryDocumentsPage = () => {
  const { projectId } = useParams()
  const ctx = useOutletContext()
  const displayName = ctx?.displayName
  return <LibraryOperate projectId={projectId} displayName={displayName} includeConnect={false} />
}

export const LibraryDesignPage = () => {
  const { projectId } = useParams()
  const ctx = useOutletContext()
  const displayName = ctx?.displayName
  return (
    <div className="space-y-6">
      <LibraryBuilder projectId={projectId} displayName={displayName} />
      <section className="border-t border-slate-200 pt-6">
        <h3 className="text-sm font-semibold text-slate-800 mb-2">Prompt templates</h3>
        <p className="text-xs text-slate-500 mb-4">
          Templates used by this library&apos;s generation pipeline.
        </p>
        <TemplatesPage />
      </section>
    </div>
  )
}

export const LibraryConnectPage = () => {
  const { projectId } = useParams()
  const ctx = useOutletContext()
  const displayName = ctx?.displayName
  return <LibraryConnectTab projectId={projectId} displayName={displayName} />
}
