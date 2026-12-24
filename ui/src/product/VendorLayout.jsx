import { VendorSidebar } from '../components/navigation/AppSidebar'
import { VENDOR_ROUTES } from '../components/navigation/nav-routes'
import { AppShell } from './AppShell'

export const VendorLayout = () => (
  <AppShell
    subtitle="Platform administration"
    sidebar={<VendorSidebar routes={VENDOR_ROUTES} />}
    mainClass="mx-auto w-full max-w-6xl px-4 py-6 sm:px-6"
  />
)
