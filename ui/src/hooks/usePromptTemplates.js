import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { toast } from 'sonner'
import {
  deletePromptTemplate,
  getPromptTemplate,
  listPromptTemplates,
  savePromptTemplate,
} from '../studio/templates-api'

export const PROMPT_TEMPLATES_KEY = ['prompt-templates']

export const usePromptTemplatesList = () =>
  useQuery({
    queryKey: PROMPT_TEMPLATES_KEY,
    queryFn: listPromptTemplates,
  })

export const usePromptTemplateDetail = (templateId) =>
  useQuery({
    queryKey: [...PROMPT_TEMPLATES_KEY, templateId],
    queryFn: () => getPromptTemplate(templateId),
    enabled: Boolean(templateId),
  })

export const usePromptTemplateMutations = () => {
  const queryClient = useQueryClient()
  const invalidate = () => queryClient.invalidateQueries({ queryKey: PROMPT_TEMPLATES_KEY })

  const saveTemplate = useMutation({
    mutationFn: savePromptTemplate,
    onSuccess: (_, vars) => {
      invalidate()
      queryClient.invalidateQueries({ queryKey: [...PROMPT_TEMPLATES_KEY, vars.id] })
      toast.success('Template saved')
    },
    onError: (err) => toast.error(err.message),
  })

  const removeTemplate = useMutation({
    mutationFn: deletePromptTemplate,
    onSuccess: () => {
      invalidate()
      toast.success('Template deleted')
    },
    onError: (err) => toast.error(err.message),
  })

  return { saveTemplate, removeTemplate, invalidate }
}
