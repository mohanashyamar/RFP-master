# Social sign-in

RAG Studio can offer Google, Microsoft, GitHub, and Apple on `/login`. A provider appears only when its credentials are set on the API process. Unconfigured providers are omitted, so the sign-in page does not show a broken button.

Each provider application must allow this redirect URI:

`{SMARTD_PUBLIC_API_URL}/api/auth/social/callback`

`SMARTD_PUBLIC_UI_URL` must be the browser origin that serves RAG Studio. `JWT_SECRET_KEY` is required, as it is for the rest of sign-in.

## Environment variables

| Provider | Required variables |
|---|---|
| Google | `GOOGLE_OAUTH_CLIENT_ID`, `GOOGLE_OAUTH_CLIENT_SECRET` |
| Microsoft | `MICROSOFT_OAUTH_CLIENT_ID`, `MICROSOFT_OAUTH_CLIENT_SECRET` |
| GitHub | `GITHUB_OAUTH_CLIENT_ID`, `GITHUB_OAUTH_CLIENT_SECRET` |
| Apple | `APPLE_OAUTH_CLIENT_ID`, `APPLE_OAUTH_TEAM_ID`, `APPLE_OAUTH_KEY_ID`, `APPLE_OAUTH_PRIVATE_KEY` |

Optional: `MICROSOFT_OAUTH_TENANT` defaults to `common`, which accepts personal and work Microsoft accounts. Set it to a tenant id to limit sign-in to that tenant.

`APPLE_OAUTH_PRIVATE_KEY` is the `.p8` key. Newlines may be stored as `\n`.

Do not put these values in the UI build or commit them.

The API calls the providers' fixed sign-in hosts: `accounts.google.com`, `oauth2.googleapis.com`, `login.microsoftonline.com`, `github.com`, `api.github.com`, and `appleid.apple.com`.

## Account rules

- The provider must return a verified email. GitHub uses a verified address from the GitHub emails API. Google and Apple must set `email_verified`. Microsoft work accounts often omit that claim; after the ID token is verified, a missing claim is treated as verified.
- A new verified email creates a passwordless account with no organization. After sign-in, that person can try the demo or ask an administrator for an invitation.
- If a password account already uses that email, social sign-in stops. The person signs in with the existing account. The social login is not attached automatically.
- A passwordless invited account can be linked when the verified email matches and the account is not already linked to that provider.
- If any of the person's organizations forces SSO, social sign-in is refused. They use that organization's SSO.
- Sign-in uses state, nonce, PKCE, and a verified ID token for Google, Microsoft, and Apple. The login attempt is single-use.

Organization SSO on `/login` is unchanged and still appears when the sign-in link includes an organization.
