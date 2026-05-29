import { NAV } from '../../studio/copy'
import Settings from '../Settings'

export const VendorPlatformSettings = () => (
  <div className="space-y-4 max-w-4xl">
    <div>
      <h1 className="text-xl font-semibold text-slate-900">{NAV.platformSettings}</h1>
      <p className="text-sm text-slate-600 mt-1">{NAV.settingsServerScope}</p>
    </div>
    <Settings variant="vendor" />
  </div>
)
