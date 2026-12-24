import { describe, expect, it } from 'vitest'
import { resolveSignedInRedirect } from './post-login-redirect'

describe('resolveSignedInRedirect', () => {
  it('does not send a trial visitor back to the previous organization', () => {
    const profile = {
      is_trial: true,
      org_grants: ['rag-studio-demo'],
    }
    expect(resolveSignedInRedirect(profile, '/app/orgs/org-a/home')).toBe(
      '/app/orgs/rag-studio-demo/home',
    )
  })

  it('keeps a deep link for an organization the account can open', () => {
    const profile = { org_grants: ['org-a', 'org-b'] }
    expect(resolveSignedInRedirect(profile, '/app/orgs/org-a/query')).toBe(
      '/app/orgs/org-a/query',
    )
  })
})
