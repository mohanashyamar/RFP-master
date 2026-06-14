import { isStructureFloating } from '../../studio/structure-floating'

export function buildStructureLayoutKey(flatNodes, tree) {
  if (flatNodes.length === 0) return ''
  return `${JSON.stringify(tree)}::${flatNodes
    .map((n) => {
      const floating = isStructureFloating(n) ? '1' : '0'
      return `${n.id}|${n.display_name}|${n.parent_id ?? ''}|${n.type}|${floating}`
    })
    .join(';')}`
}
