/** Map internal compatibility codes to plain-language copy (consumer UI only). */

export const COMPAT_MESSAGES = {
  DIMENSION_MISMATCH: {
    title: 'Rebuild knowledge base',
    body: 'You changed the indexing model. Rebuild the knowledge base to continue.',
    action: 'Rebuild now',
  },
  CHUNK_TOO_LARGE: {
    title: 'Passages too long',
    body: 'Passages are too long for the selected quality tier.',
    action: 'Use Balanced stack',
  },
  REINGEST_REQUIRED: {
    title: 'Rebuild required',
    body: 'File processing settings changed.',
    action: 'Rebuild',
  },
  RERANK_RESTART: {
    title: 'Restart assistant',
    body: 'Search model updated. Restart the assistant.',
    action: 'Restart',
  },
  CHUNK_OVERLAP_INVALID: {
    title: 'Adjust passage settings',
    body: 'Passage overlap must be smaller than passage size.',
    action: 'Fix settings',
  },
  STACK_SWITCH: {
    title: 'Rebuild knowledge base',
    body: 'You changed the search quality tier. Rebuild to continue.',
    action: 'Rebuild now',
  },
  RERANK_INCOMPATIBLE: {
    title: 'Search stack',
    body: 'Choose a recommended search quality tier.',
    action: 'Change stack',
  },
}

export const STATUS_LABELS = {
  ready: 'Search ready',
  rebuild_required: 'Rebuild required',
  restart_required: 'Restart required',
}

export const mapIssueToUser = (issue) => {
  const mapped = COMPAT_MESSAGES[issue.code]
  if (mapped) return { ...mapped, code: issue.code, severity: issue.severity }
  return {
    title: 'Check settings',
    body: issue.message,
    action: 'Review',
    code: issue.code,
    severity: issue.severity,
  }
}
