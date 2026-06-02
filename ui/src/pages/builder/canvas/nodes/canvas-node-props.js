import PropTypes from 'prop-types'

export const canvasNodeCallbacksPropType = PropTypes.shape({
  onRenameNode: PropTypes.func,
  onRenameOrg: PropTypes.func,
  onAddChild: PropTypes.func,
  onDelete: PropTypes.func,
  onOpenLibrary: PropTypes.func,
  onReparent: PropTypes.func,
  onDisconnectLink: PropTypes.func,
})

export const canvasNodeDataPropType = PropTypes.shape({
  id: PropTypes.string,
  display_name: PropTypes.string,
  project_id: PropTypes.string,
  status: PropTypes.string,
  childCount: PropTypes.number,
  isDropTarget: PropTypes.bool,
  isFloating: PropTypes.bool,
  showSourceHandle: PropTypes.bool,
  callbacks: canvasNodeCallbacksPropType,
})

export const canvasNodePropTypes = {
  data: canvasNodeDataPropType.isRequired,
  selected: PropTypes.bool,
}

export const pluralSuffix = (count, suffixIfPlural) => (count === 1 ? '' : suffixIfPlural)

export const renameCardA11yProps = (startEdit) => ({
  role: 'button',
  tabIndex: 0,
  onDoubleClick: startEdit,
  onKeyDown: (event) => {
    if (event.key === 'Enter' || event.key === ' ') {
      event.preventDefault()
      startEdit(event)
    }
  },
})
