import { clearAuthSession, setAuthTokens } from '../lib/auth-session'
import { authFetchJson } from './auth-api'

// --- Base64URL helpers for WebAuthn ArrayBuffer serialization ---

export const base64UrlToBuffer = (value) => {
  const base64 = String(value || '').replace(/-/g, '+').replace(/_/g, '/')
  const padded = base64 + '='.repeat((4 - (base64.length % 4)) % 4)
  const binary = window.atob(padded)
  const bytes = new Uint8Array(binary.length)
  for (let i = 0; i < binary.length; i += 1) {
    bytes[i] = binary.charCodeAt(i)
  }
  return bytes.buffer
}

export const bufferToBase64Url = (buffer) => {
  const bytes = new Uint8Array(buffer)
  let binary = ''
  for (let i = 0; i < bytes.byteLength; i += 1) {
    binary += String.fromCharCode(bytes[i])
  }
  return window.btoa(binary).replace(/\+/g, '-').replace(/\//g, '_').replace(/=+$/g, '')
}

export const isPasskeySupported = () =>
  typeof window !== 'undefined' &&
  typeof window.PublicKeyCredential !== 'undefined' &&
  typeof navigator !== 'undefined' &&
  Boolean(navigator.credentials)

// --- Passwordless Email OTP Sign-In ---

export const requestEmailOtp = ({ email, cfTurnstileToken = '' }) => {
  const body = { email }
  if (cfTurnstileToken && cfTurnstileToken.trim()) {
    body.cf_turnstile_token = cfTurnstileToken.trim()
  }
  return authFetchJson('/api/auth/otp/request', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export const verifyEmailOtp = async ({ email, code, mfaCode = '', persist = true }) => {
  const body = { email, code }
  if (mfaCode && mfaCode.trim()) body.mfa_code = mfaCode.trim()
  const data = await authFetchJson('/api/auth/otp/verify', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  if (data?.access_token) {
    setAuthTokens({ ...data, persist })
  }
  return data
}

// --- WebAuthn / FIDO2 Passkeys ---

export const fetchPasskeys = () => authFetchJson('/api/auth/passkeys')

export const registerNewPasskey = async ({ name = 'Passkey' } = {}) => {
  if (!isPasskeySupported()) {
    throw new Error('Passkeys are not supported in this browser.')
  }
  const { options } = await authFetchJson('/api/auth/passkeys/register/options', {
    method: 'POST',
    body: JSON.stringify({}),
  })
  const publicKey = {
    ...options,
    challenge: base64UrlToBuffer(options.challenge),
    user: {
      ...options.user,
      id: base64UrlToBuffer(options.user.id),
    },
    excludeCredentials: (options.excludeCredentials || []).map((cred) => ({
      ...cred,
      id: base64UrlToBuffer(cred.id),
    })),
  }
  const credential = await navigator.credentials.create({ publicKey })
  if (!credential) {
    throw new Error('Passkey creation was cancelled.')
  }
  const serialized = {
    id: credential.id,
    rawId: bufferToBase64Url(credential.rawId),
    type: credential.type,
    response: {
      clientDataJSON: bufferToBase64Url(credential.response.clientDataJSON),
      attestationObject: bufferToBase64Url(credential.response.attestationObject),
      transports:
        typeof credential.response.getTransports === 'function'
          ? credential.response.getTransports()
          : [],
    },
  }
  return authFetchJson('/api/auth/passkeys/register/verify', {
    method: 'POST',
    body: JSON.stringify({ name: name.trim() || 'Passkey', credential: serialized }),
  })
}

export const deletePasskey = (passkeyId) =>
  authFetchJson(`/api/auth/passkeys/${encodeURIComponent(passkeyId)}`, {
    method: 'DELETE',
  })

export const signInWithPasskey = async ({ email = '', persist = true } = {}) => {
  if (!isPasskeySupported()) {
    throw new Error('Passkeys are not supported in this browser.')
  }
  const body = email && email.trim() ? { email: email.trim() } : {}
  const { options } = await authFetchJson('/api/auth/passkeys/login/options', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  const publicKey = {
    ...options,
    challenge: base64UrlToBuffer(options.challenge),
    allowCredentials: (options.allowCredentials || []).map((cred) => ({
      ...cred,
      id: base64UrlToBuffer(cred.id),
    })),
  }
  const assertion = await navigator.credentials.get({ publicKey })
  if (!assertion) {
    throw new Error('Passkey sign-in was cancelled.')
  }
  const serialized = {
    id: assertion.id,
    rawId: bufferToBase64Url(assertion.rawId),
    type: assertion.type,
    response: {
      clientDataJSON: bufferToBase64Url(assertion.response.clientDataJSON),
      authenticatorData: bufferToBase64Url(assertion.response.authenticatorData),
      signature: bufferToBase64Url(assertion.response.signature),
      userHandle: assertion.response.userHandle
        ? bufferToBase64Url(assertion.response.userHandle)
        : null,
    },
  }
  const data = await authFetchJson('/api/auth/passkeys/login/verify', {
    method: 'POST',
    body: JSON.stringify({ credential: serialized }),
  })
  if (data?.access_token) {
    setAuthTokens({ ...data, persist })
  }
  return data
}

// --- Set Local Password (social-only / passkey-only users) ---

export const setLocalPassword = ({ newPassword }) =>
  authFetchJson('/api/auth/password/set', {
    method: 'POST',
    body: JSON.stringify({ new_password: newPassword }),
  })

// --- Self-Service Account Deletion ---

export const requestAccountDeleteOtp = () =>
  authFetchJson('/api/auth/account/delete/request-otp', {
    method: 'POST',
    body: JSON.stringify({}),
  })

export const deleteMyAccount = async ({ confirmPhrase, currentPassword = '', otpCode = '' }) => {
  const body = { confirm_phrase: confirmPhrase }
  if (currentPassword) body.current_password = currentPassword
  if (otpCode) body.otp_code = otpCode
  const data = await authFetchJson('/api/auth/account/delete', {
    method: 'POST',
    body: JSON.stringify(body),
  })
  clearAuthSession()
  return data
}
