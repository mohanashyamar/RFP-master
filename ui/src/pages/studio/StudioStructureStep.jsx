import { StructureEditorPanel } from '../builder/StructureEditorPanel'
import PropTypes from 'prop-types'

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

StudioStructureStep.propTypes = {
  busy: PropTypes.bool,
  onCollectionSelect: PropTypes.func,
  onSelectNode: PropTypes.func,
  onStructurePath: PropTypes.func,
  selectedNodeId: PropTypes.string,
  setBusy: PropTypes.func,
  setError: PropTypes.func,
  storageProfileLabel: PropTypes.string,
}
