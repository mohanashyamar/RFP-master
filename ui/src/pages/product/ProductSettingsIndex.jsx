import Settings from '../Settings'

export const ProductSettingsIndex = () => (
  <div>
    <p className="text-sm text-slate-600 mb-4">
      Configure inference providers and retrieval tuning for all libraries on this server.
    </p>
    <Settings />
  </div>
)
