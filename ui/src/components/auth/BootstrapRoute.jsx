import PropTypes from 'prop-types'
import { Navigate } from 'react-router-dom'
import { showBootstrapLogin } from '../../lib/bootstrap-login'

export const BootstrapRoute = ({ children }) => {
  if (!showBootstrapLogin) {
    return <Navigate to="/login" replace />
  }
  return children
}

BootstrapRoute.propTypes = {
  children: PropTypes.node.isRequired,
}
