import { addOptionsFromRules } from '../../studio/structure-rules-utils'

/** Add buttons allowed under a parent node type from API structure rules. */
export function getAddOptionsForParent(structureRules, parentType) {
  if (!structureRules || !parentType) return []
  const addOptions = addOptionsFromRules(structureRules)
  return addOptions.filter((o) => o.parentTypes.includes(parentType))
}

/** Whether the node should show an outgoing connection handle. */
export function nodeAllowsOutgoingConnections(structureRules, nodeType) {
  return getAddOptionsForParent(structureRules, nodeType).length > 0
}
