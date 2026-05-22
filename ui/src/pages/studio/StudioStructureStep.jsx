import { StructureEditorPanel } from '../builder/StructureEditorPanel'

export const StudioStructureStep = ({
  busy,
  setBusy,
  setError,
  selectedNodeId,
  onSelectNode,
  onCollectionSelect,
  onStructurePath,
  storageProfileLabel,
}) => (
  <StructureEditorPanel
    selectedNodeId={selectedNodeId}
    onSelectNode={onSelectNode}
    onCollectionSelect={onCollectionSelect}
    onStructurePath={onStructurePath}
    storageProfileLabel={storageProfileLabel}
    busy={busy}
    setBusy={setBusy}
    setError={setError}
    showHeader
  />
)
