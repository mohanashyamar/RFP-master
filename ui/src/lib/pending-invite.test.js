import { beforeEach, describe, expect, it } from 'vitest'
import {
  buildInviteAcceptPath,
  buildLoginWithInviteHref,
  buildSignUpWithInviteHref,
  clearPendingInviteToken,
  getPendingInviteToken,
  savePendingInviteToken,
} from './pending-invite'

describe('pending-invite helper', () => {
  beforeEach(() => {
    window.sessionStorage.clear()
  })

  it('saves, reads, and clears the pending invite token', () => {
    expect(getPendingInviteToken()).toBe('')
    savePendingInviteToken('  tok-abc-123  ')
    expect(getPendingInviteToken()).toBe('tok-abc-123')
    clearPendingInviteToken()
    expect(getPendingInviteToken()).toBe('')
  })

  it('builds invite accept, login, and signup URLs safely', () => {
    expect(buildInviteAcceptPath('tok+1')).toBe('/invite/accept#token=tok%2B1')
    expect(buildLoginWithInviteHref({ token: 'tok-1', orgId: 'acme', email: 'a@acme.test' })).toBe(
      '/login?invite=tok-1&org=acme&email=a%40acme.test',
    )
    expect(buildSignUpWithInviteHref('tok-1')).toBe('/signup?invite=tok-1')
  })
})
