import { PageHeader } from '../../components/PageHeader'
import { NAV } from '../../studio/copy'
import Settings from '../Settings'

export const VendorPlatformSettings = () => (
  <div className="space-y-4">
    <PageHeader title={NAV.platformSettings} description={NAV.settingsServerScope} />
    <Settings variant="vendor" />
  </div>
)
