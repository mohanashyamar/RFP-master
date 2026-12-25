import { render, waitFor } from '@testing-library/react'
import { beforeEach, describe, expect, it, vi } from 'vitest'
import { InferenceStackProvider } from './InferenceStackContext'

const requestJson = vi.fn()

vi.mock('../lib/api-client', () => ({
  requestJson: (...args) => requestJson(...args),
}))

vi.mock('./AuthContext', () => ({
  useAuth: () => ({
    isAuthenticated: false,
    isLoading: false,
    user: null,
  }),
}))

describe('InferenceStackProvider', () => {
  beforeEach(() => {
    requestJson.mockReset()
  })

  it('does not request admin configuration before sign-in', async () => {
    render(
      <InferenceStackProvider>
        <div>child</div>
      </InferenceStackProvider>,
    )
    await waitFor(() => {
      expect(requestJson).not.toHaveBeenCalled()
    })
  })
})
