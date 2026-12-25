import { useEffect, useState } from 'react'
import { useOutletContext, useParams } from 'react-router-dom'
import { useAuth } from '../../context/AuthContext'
import { useOrg } from '../../context/OrgContext'
import { useOrgRole } from '../../hooks/useOrgRole'
import { markOnboardingStep } from '../../lib/onboarding-progress'
import { LibraryBuilder } from './LibraryBuilder'
import { LibraryConnectTab } from './LibraryConnectTab'
import LibraryOperate from './LibraryOperate'
import TemplatesPage from '../TemplatesPage'

export const LibraryDocumentsPage = () => {
  const { projectId } = useParams()
  const ctx = useOutletContext()
  const { user } = useAuth()
  const displayName = ctx?.displayName
  useEffect(() => {
    markOnboardingStep(user?.user_id, 'documents')
  }, [user?.user_id])
  return <LibraryOperate projectId={projectId} displayName={displayName} includeConnect={false} />
}

export const LibraryDesignPage = () => {
  const { projectId } = useParams()
  const ctx = useOutletContext()
  const displayName = ctx?.displayName
  const { activeOrgId } = useOrg()
  const { canManageStructure } = useOrgRole(activeOrgId)
  const [pipelineDirty, setPipelineDirty] = useState(false)
  const [templatesDirty, setTemplatesDirty] = useState(false)
  const pageDirty = canManageStructure && (pipelineDirty || templatesDirty)

  return (
    <div className="space-y-6">
      {pageDirty && (
        <output className="text-sm text-amber-800 bg-amber-50 border border-amber-200 rounded-lg px-3 py-2 block">
          Unsaved changes on this page — save the pipeline and prompt templates before leaving.
        </output>
      )}
      <LibraryBuilder
        projectId={projectId}
        displayName={displayName}
        onDirtyChange={setPipelineDirty}
      />
      <section className="border-t border-slate-200 pt-6">
        <h3 className="text-sm font-semibold text-slate-800 mb-2">Prompt templates</h3>
        <p className="text-xs text-slate-500 mb-4">
          Templates used by this library&apos;s generation pipeline.
        </p>
        <TemplatesPage embedded readOnly={!canManageStructure} onDirtyChange={setTemplatesDirty} />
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
