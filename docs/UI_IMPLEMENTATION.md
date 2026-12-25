# UI implementation

- Entry: `ui/src/main.jsx` mounts `ProductApp`.
- Authenticated tenant routes are under `/app/orgs/:orgId`.
- Legacy paths such as `/query` and `/libraries` require a session, then redirect into the tenant route.
- Rebuild `ui/dist` with `npm run build` in `ui/` when UI source changes. `ui/dist` is tracked.
