/** Dev-only bootstrap login shortcuts (org-ID portal, admin/admin users). */

export const showBootstrapLogin =
  import.meta.env.DEV && import.meta.env.VITE_ENABLE_BOOTSTRAP_LOGIN === 'true'

export const bootstrapLoginDefaults = () => ({
  orgId: import.meta.env.VITE_DEV_ORG_ID || '',
  username: import.meta.env.VITE_DEV_USERNAME || '',
})
