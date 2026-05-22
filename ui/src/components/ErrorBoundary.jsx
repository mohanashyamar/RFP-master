import PropTypes from 'prop-types'
import React from 'react'

export class ErrorBoundary extends React.Component {
  constructor(props) {
    super(props)
    this.state = { error: null }
  }

  static getDerivedStateFromError(error) {
    return { error }
  }

  render() {
    if (this.state.error) {
      return (
        <div className="p-6 text-red-700 bg-red-50 border border-red-200 rounded-lg m-4">
          <p className="font-semibold">Something went wrong in this section.</p>
          <p className="text-sm mt-1 text-red-600">{this.state.error.message}</p>
          <button
            type="button"
            className="mt-3 text-sm underline text-red-800"
            onClick={() => this.setState({ error: null })}
          >
            Try again
          </button>
        </div>
      )
    }
    return this.props.children
  }
}

ErrorBoundary.propTypes = {
  children: PropTypes.node,
}
