export function childContextPrefix({ hasChildren, isDivision, isTeam, childCount }) {
  if (!hasChildren || (!isDivision && !isTeam)) {
    return ''
  }
  const label = isDivision ? 'division' : 'team'
  return `This ${label} has ${childCount} child node(s). `
}

export function cascadeArchiveDescription({ hasChildren, isCollection }) {
  if (hasChildren) {
    return 'Deletes this node and all child teams/collections (archives libraries).'
  }
  if (isCollection) {
    return 'Archives documents and removes the collection from the tree.'
  }
  return 'Removes this node from the organization tree.'
}
