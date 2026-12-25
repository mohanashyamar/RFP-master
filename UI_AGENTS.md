# UI agents

Product UI code is in `ui/`. The dev server listens on port 3000 and proxies `/api` to the API.

- Tenant pages render inside `TenantLayout`.
- Onboarding is `/onboarding` and uses the same tenant chrome.
- Wizard step changes write `?step=` on the onboarding URL.
- See `docs/UI_IMPLEMENTATION.md`.
