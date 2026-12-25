/** Actionable error copy for social OAuth & enterprise SSO callbacks, plus pending-signup storage. */

const PENDING_SIGNUP_KEY = 'rag-studio:pending-signup-verify'
const PENDING_SIGNUP_TTL_MS = 30 * 60 * 1000

const SOCIAL_PROVIDER_LABELS = {
  google: 'Google',
  microsoft: 'Microsoft',
  github: 'GitHub',
  apple: 'Apple',
}

const formatSocialProvider = (provider) => {
  const key = String(provider || '').trim().toLowerCase()
  return SOCIAL_PROVIDER_LABELS[key] || ''
}

export const describeSocialError = (code, provider = '') => {
  const providerName = formatSocialProvider(provider)
  switch (String(code || '').trim().toLowerCase()) {
    case 'account_not_found':
      return providerName
        ? `No account exists for this ${providerName} account yet. Create an account first to sign in.`
        : 'No account exists for this social account yet. Create an account first to sign in.'
    case 'terms_required':
      return 'Please accept the Terms of Service and Privacy Policy before signing up with a social provider.'
    case 'signup_disabled':
      return 'Self-service account creation is turned off on this server. Ask your organization administrator to invite you.'
    case 'cancelled':
      return 'Sign-in was cancelled at the provider. Choose a provider again, or sign in with your email and password.'
    case 'state_expired':
      return 'Your sign-in session expired before returning from the provider. Start social sign-in again.'
    case 'state_invalid':
      return 'That sign-in link was already used or is no longer valid. Start social sign-in again.'
    case 'unverified_email':
      return 'That sign-in provider did not confirm a verified email. Try again to verify an email, or sign in with email and password.'
    case 'account_exists':
      return 'An account already uses this email. Sign in with your existing account to connect social sign-in.'
    case 'force_sso':
      return 'Your organization requires Single Sign-On. Open the sign-in link from your organization.'
    default:
      return 'Social sign-in did not finish. Try again, or sign in with your email and password.'
  }
}

export const describeSsoError = (code) => {
  switch (String(code || '').trim().toLowerCase()) {
    case 'cancelled':
      return 'SSO sign-in was cancelled at your identity provider. Start SSO again when you are ready.'
    case 'state_expired':
      return 'Your SSO sign-in session expired. Start SSO again from the sign-in page.'
    case 'state_invalid':
      return 'That SSO sign-in session was already used or is invalid. Start SSO again.'
    case 'sso_not_member':
      return 'Your account is not a member of this organization yet. Ask your organization administrator to invite you.'
    case 'sso_domain_not_allowed':
      return 'Your email domain is not allowed for automatic SSO sign-in in this organization. Ask your administrator for access.'
    case 'sso_email_unverified':
      return 'Your identity provider did not supply a verified email address. Ask your IT administrator to check your SSO profile.'
    case 'sso_inactive':
      return 'This account has been deactivated. Contact your organization administrator for help.'
    default:
      return 'SSO sign-in did not finish. Start SSO again, or sign in with your email and password.'
  }
}

export const savePendingSignupState = (email) => {
  const cleaned = String(email || '').trim().toLowerCase()
  if (!cleaned) return
  try {
    window.sessionStorage.setItem(
      PENDING_SIGNUP_KEY,
      JSON.stringify({ email: cleaned, savedAt: Date.now() }),
    )
  } catch {
    // Ignore storage quota / private mode failures
  }
}

export const getPendingSignupState = () => {
  try {
    const raw = window.sessionStorage.getItem(PENDING_SIGNUP_KEY)
    if (!raw) return null
    const parsed = JSON.parse(raw)
    if (!parsed || typeof parsed.email !== 'string' || !parsed.email.trim()) return null
    if (typeof parsed.savedAt === 'number' && Date.now() - parsed.savedAt > PENDING_SIGNUP_TTL_MS) {
      window.sessionStorage.removeItem(PENDING_SIGNUP_KEY)
      return null
    }
    return { email: parsed.email.trim() }
  } catch {
    return null
  }
}

export const clearPendingSignupState = () => {
  try {
    window.sessionStorage.removeItem(PENDING_SIGNUP_KEY)
  } catch {
    // Ignore
  }
}
