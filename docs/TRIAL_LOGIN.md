# Trial login for visitors

Trial login lets a visitor open Nexus RAG Platform, enter a read-only demo organization, and ask questions about synthetic sample documents. It is off until you enable it.

## Enable in production

1. Keep the existing identity settings: `PROJECT_STORE=postgres`, `DATABASE_URL`, and `JWT_SECRET_KEY`.
2. Set `TRIAL_LOGIN_ENABLED=true` on the API process and restart it.
3. Confirm the embedding service used by other libraries is reachable. The API seeds the demo library on startup and again when the first trial starts.
4. Open `/login`. Visitors should see **Try the demo** above the email and password form.

Optional settings:

| Variable | Default | Purpose |
|---|---|---|
| `TRIAL_SESSION_MINUTES` | `60` | Trial access and refresh lifetime. Minimum 5. |
| `TRIAL_DEMO_ORG_ID` | `rag-studio-demo` | Demo organization id. |
| `TRIAL_DEMO_PROJECT_ID` | `rag-studio-demo` | Demo library id. |
| `TRIAL_START_RATE_LIMIT_PER_MINUTE` | `10` | Trial starts allowed per client IP each minute. |
| `TRUSTED_PROXY_IPS` | empty | Comma-separated proxy addresses allowed to supply `X-Forwarded-For`. Leave empty unless the API sits behind a trusted proxy. |

Do not put a shared trial password in the UI build. Each trial start creates a passwordless visitor account and a short-lived session. Refreshing that session keeps the original trial deadline. It does not start a new trial window.

## What visitors can do

- Sign in with **Try the demo** on `/login`.
- Land in the demo organization without an organization picker.
- Read the sample documents, ask a question, and open a citation.

Trial sessions cannot upload, delete, or change settings, members, invitations, API keys, or model configuration. The API rejects those requests even if a client calls them directly.

## Sign-in pages

- `/login` is the visitor sign-in page.
- `/login/portal` and `/login/org` redirect to `/login` unless the development bootstrap flag is on.
- `/login/vendor` stays available by direct URL for platform administrators. It is not linked from the visitor sign-in page.

## Turn trial login off

Unset `TRIAL_LOGIN_ENABLED` or set it to `false`, then restart the API. Existing trial sessions expire on their own schedule.
