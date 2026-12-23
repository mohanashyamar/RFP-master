# Improvement implementation

1. Trace the route to the kernel function that owns the behavior.
2. Keep org isolation checks on the request path. Do not fall back to the process-wide manifest for org queries.
3. Add or update a test under `tests/` for the behavior you changed.
4. Run the targeted pytest files, then the UI build if `ui/` changed.
