# Social Sign-In Setup

Users can sign in or sign up with **Google**, **Microsoft**, **GitHub**, or **Apple** on `/login` and `/signup`.
Buttons appear only for providers whose credentials are configured in the environment.

## Callback URL

Register one callback URL with every enabled provider:

```text
<SMARTD_PUBLIC_API_URL>/api/auth/social/callback
```

Set both public URLs in the API environment:

```env
SMARTD_PUBLIC_API_URL=https://api.example.com
SMARTD_PUBLIC_UI_URL=https://app.example.com
```

## Provider Credentials

- **Google**: `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET`
- **Microsoft**: `MICROSOFT_OAUTH_CLIENT_ID`, `MICROSOFT_OAUTH_CLIENT_SECRET`, optional `MICROSOFT_OAUTH_TENANT` (defaults to `common`)
- **GitHub**: `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET`
- **Apple**: `APPLE_OAUTH_CLIENT_ID`, `APPLE_OAUTH_TEAM_ID`, `APPLE_OAUTH_KEY_ID`, `APPLE_OAUTH_PRIVATE_KEY`

## Security, Account Linking & Provisioning Rules

- **Verified email requirement**: Google and Apple must supply `email_verified: true`. Microsoft requires `email_verified: true`, `xms_edov: true`, or an explicitly pinned single-tenant `MICROSOFT_OAUTH_TENANT`. GitHub requires a verified email from `/user/emails`.
- **Unverified or hidden provider email fallback**: When a provider omits a verified email (for example GitHub with a private email or multi-tenant Microsoft without `xms_edov`), Nexus RAG Platform stores a 10-minute pending session and redirects to `/login/social/verify-email`. The user enters their email, verifies a 6-digit OTP (`purpose=social_email_verify`), and completes sign-in or account linking.
- **Existing local password account linking**: A social login never silently merges into an existing password account. Instead, Nexus RAG Platform issues a 10-minute pending link token and redirects to `/login/social/link`, where the user authenticates with their existing password (and MFA if enabled) to confirm linking.
- **Linked provider management**: Authenticated users can list linked providers via `GET /api/auth/social/links` and unlink via `DELETE /api/auth/social/links/{provider}`. Unlinking is blocked if it would remove the user's only sign-in method while `password_login_enabled=false`.
- **Workspace & invitation provisioning**:
  - If an open organization invitation matches the verified email (passed via `?invite=`), the user joins the invited organization without creating a separate personal workspace.
  - Otherwise, when `AUTH_SELF_SIGNUP_ENABLED=true`, brand-new social users automatically receive an isolated personal workspace.
  - Users in force-SSO organizations are blocked from social sign-in (`social_error=force_sso`).
- **Deep links**: Optional relative `?next=/app/...` paths are validated, persisted on the OAuth attempt, and honored after `/login/social/callback`.
- **Distinct error codes**: `cancelled` (user cancelled at provider), `state_expired`, `state_invalid`, `unverified_email`, `account_exists`, `force_sso`, and `failed`.
