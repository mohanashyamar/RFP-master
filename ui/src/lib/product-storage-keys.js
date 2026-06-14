/** Browser storage keys for RAG Studio (SmartD product UI). */

export const PRODUCT_STORAGE_PREFIX = 'rag-studio:'

export const buildProductStorageKey = (suffix) => `${PRODUCT_STORAGE_PREFIX}${suffix}`

export const getStoredValue = (storage, suffix) => {
  try {
    return storage.getItem(buildProductStorageKey(suffix)) ?? ''
  } catch {
    return ''
  }
}

export const setStoredValue = (storage, suffix, value) => {
  const key = buildProductStorageKey(suffix)
  try {
    if (value) {
      storage.setItem(key, value)
    } else {
      storage.removeItem(key)
    }
  } catch {
    /* private mode / quota */
  }
}

export const TEMPLATE_DRAG_MIME = 'application/x-rag-studio-template-id'
export const PIPELINE_BLOCK_DRAG_MIME = 'application/x-rag-studio-pipeline-block'

export const readTemplateDragId = (dataTransfer) => {
  if (!dataTransfer) {
    return ''
  }
  return dataTransfer.getData(TEMPLATE_DRAG_MIME) || dataTransfer.getData('text/plain') || ''
}

export const readPipelineBlockDragId = (dataTransfer) => {
  if (!dataTransfer) {
    return ''
  }
  return dataTransfer.getData(PIPELINE_BLOCK_DRAG_MIME) || ''
}

export const writePipelineBlockDragId = (dataTransfer, blockId) => {
  if (!dataTransfer || !blockId) {
    return
  }
  dataTransfer.setData(PIPELINE_BLOCK_DRAG_MIME, blockId)
  dataTransfer.setData('text/plain', blockId)
}

export const writeTemplateDragId = (dataTransfer, templateId) => {
  if (!dataTransfer || !templateId) {
    return
  }
  dataTransfer.setData(TEMPLATE_DRAG_MIME, templateId)
  dataTransfer.setData('text/plain', templateId)
}
