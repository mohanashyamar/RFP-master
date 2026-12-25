import { resolveApiUrl } from '../../lib/api-base-url'

const normalizeIntent = (intent) => (intent === 'signup' ? 'signup' : 'login')

export const buildSocialAuthorizeHref = (
  providerId,
  { inviteToken = '', nextPath = '', intent = 'login', acceptTerms = false, termsVersion = '' } = {},
) => {
  const resolvedIntent = normalizeIntent(intent)
  const params = new URLSearchParams()
  params.set('intent', resolvedIntent)
  if (inviteToken && inviteToken.trim()) params.set('invite', inviteToken.trim())
  if (nextPath && nextPath.trim()) params.set('next', nextPath.trim())
  if (resolvedIntent === 'signup' && acceptTerms) {
    params.set('accept_terms', 'true')
    if (termsVersion && termsVersion.trim()) {
      params.set('terms_version', termsVersion.trim())
    }
  }
  const query = params.toString()
  return resolveApiUrl(
    `/api/auth/social/${encodeURIComponent(providerId)}/authorize${query ? `?${query}` : ''}`,
  )
}

const ProviderIcon = ({ providerId }) => {
  switch (String(providerId || '').toLowerCase()) {
    case 'google':
      return (
        <svg className="h-4 w-4 shrink-0" viewBox="0 0 24 24" aria-hidden="true">
          <path
            fill="#4285F4"
            d="M23.49 12.27c0-.79-.07-1.54-.2-2.27H12v4.3h6.44a5.5 5.5 0 0 1-2.39 3.61v3h3.86c2.26-2.08 3.58-5.15 3.58-8.64Z"
          />
          <path
            fill="#34A853"
            d="M12 24c3.24 0 5.95-1.07 7.93-2.91l-3.86-3c-1.07.72-2.44 1.14-4.07 1.14-3.13 0-5.78-2.11-6.73-4.96H1.28v3.1A12 12 0 0 0 12 24Z"
          />
          <path
            fill="#FBBC05"
            d="M5.27 14.27A7.2 7.2 0 0 1 4.9 12c0-.79.14-1.56.37-2.27V6.63H1.28A12 12 0 0 0 0 12c0 1.94.46 3.77 1.28 5.37l3.99-3.1Z"
          />
          <path
            fill="#EA4335"
            d="M12 4.77c1.76 0 3.34.61 4.59 1.8l3.44-3.44C17.95 1.19 15.24 0 12 0A12 12 0 0 0 1.28 6.63l3.99 3.1c.95-2.85 3.6-4.96 6.73-4.96Z"
          />
        </svg>
      )
    case 'microsoft':
      return (
        <svg className="h-4 w-4 shrink-0" viewBox="0 0 21 21" aria-hidden="true">
          <rect x="1" y="1" width="9" height="9" fill="#F25022" />
          <rect x="11" y="1" width="9" height="9" fill="#7FBA00" />
          <rect x="1" y="11" width="9" height="9" fill="#00A4EF" />
          <rect x="11" y="11" width="9" height="9" fill="#FFB900" />
        </svg>
      )
    case 'github':
      return (
        <svg className="h-4 w-4 shrink-0 text-slate-900" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path
            fillRule="evenodd"
            clipRule="evenodd"
            d="M12 .5C5.65.5.5 5.65.5 12c0 5.08 3.29 9.39 7.86 10.91.58.11.79-.25.79-.56 0-.28-.01-1.02-.02-2-3.2.7-3.88-1.54-3.88-1.54-.52-1.33-1.28-1.69-1.28-1.69-1.05-.72.08-.7.08-.7 1.16.08 1.77 1.19 1.77 1.19 1.03 1.76 2.7 1.25 3.36.96.1-.75.4-1.25.73-1.54-2.55-.29-5.24-1.28-5.24-5.69 0-1.26.45-2.29 1.19-3.09-.12-.29-.52-1.46.11-3.05 0 0 .97-.31 3.18 1.18a11.1 11.1 0 0 1 5.79 0c2.21-1.49 3.18-1.18 3.18-1.18.63 1.59.23 2.76.11 3.05.74.8 1.19 1.83 1.19 3.09 0 4.42-2.69 5.39-5.26 5.68.41.36.78 1.06.78 2.14 0 1.55-.01 2.8-.01 3.18 0 .31.21.68.8.56A11.51 11.51 0 0 0 23.5 12C23.5 5.65 18.35.5 12 .5Z"
          />
        </svg>
      )
    case 'apple':
      return (
        <svg className="h-4 w-4 shrink-0 text-slate-900" viewBox="0 0 24 24" fill="currentColor" aria-hidden="true">
          <path d="M16.36 12.7c.02 2.27 1.99 3.03 2.01 3.04-.02.05-.31 1.07-1.03 2.12-.62.91-1.27 1.82-2.29 1.84-1 .02-1.32-.59-2.46-.59-1.14 0-1.5.57-2.44.61-.98.04-1.73-.98-2.36-1.89-1.28-1.85-2.26-5.23-.95-7.51.65-1.13 1.82-1.85 3.09-1.87.96-.02 1.87.65 2.46.65.59 0 1.7-.8 2.86-.68.49.02 1.86.2 2.74 1.49-.07.04-1.64.96-1.63 2.79ZM14.55 6.32c.52-.63.87-1.51.78-2.39-.75.03-1.67.5-2.21 1.13-.48.55-.9 1.45-.79 2.31.84.07 1.7-.42 2.22-1.05Z" />
        </svg>
      )
    default:
      return null
  }
}

const SocialProviderButtons = ({
  providers = [],
  inviteToken = '',
  nextPath = '',
  intent = 'login',
  acceptTerms = false,
  termsVersion = '',
  requireTerms = false,
  onTermsRequired = null,
  dividerLabel = 'or continue with',
}) => {
  if (!Array.isArray(providers) || providers.length === 0) return null
  const resolvedIntent = normalizeIntent(intent)
  const verb = resolvedIntent === 'signup' ? 'Sign up with' : 'Continue with'

  const handleClick = (event) => {
    if (requireTerms && !acceptTerms) {
      event.preventDefault()
      if (typeof onTermsRequired === 'function') {
        onTermsRequired()
      }
    }
  }

  return (
    <div className="mt-5">
      <div className="relative flex items-center">
        <div className="flex-grow border-t border-slate-200" />
        <span className="mx-3 text-xs text-slate-500">{dividerLabel}</span>
        <div className="flex-grow border-t border-slate-200" />
      </div>
      <div className="mt-3 grid grid-cols-1 gap-2.5 sm:grid-cols-2">
        {providers.map((provider) => (
          <a
            key={provider.id}
            href={buildSocialAuthorizeHref(provider.id, {
              inviteToken,
              nextPath,
              intent: resolvedIntent,
              acceptTerms,
              termsVersion,
            })}
            onClick={handleClick}
            className="flex items-center justify-center gap-2 rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm font-medium text-slate-700 transition hover:bg-slate-50"
          >
            <ProviderIcon providerId={provider.id} />
            <span>
              {verb} {provider.label}
            </span>
          </a>
        ))}
      </div>
    </div>
  )
}

export default SocialProviderButtons
