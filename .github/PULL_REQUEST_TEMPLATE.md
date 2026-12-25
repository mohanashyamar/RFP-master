## Summary
- What changed and why?

## Target Branch
- [ ] Feature/fix PR into `staging`
- [ ] Promotion PR from `staging` into `main` (verified staging tag: `staging-____________`)

## Verification Checklist
- [ ] Required CI checks pass (`test`, `ui`, `docker-build`)
- [ ] No secrets, tokens, or `.env` files committed
- [ ] Database migrations (if any) are backward-compatible or noted in release notes
- [ ] Rollback path verified (previous commit tag can be restored via `env-rollback.sh`)
