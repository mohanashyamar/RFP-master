/** HTTP error with status code for status-aware fallbacks (404 client build, auth redirect, etc.). */

export class ApiHttpError extends Error {
  constructor(message, { status = 0, body = null } = {}) {
    super(message)
    this.name = 'ApiHttpError'
    this.status = status
    this.body = body
  }

  get isAuthError() {
    return this.status === 401
  }

  get isForbidden() {
    return this.status === 403
  }

  get isNotFound() {
    return this.status === 404
  }
}
