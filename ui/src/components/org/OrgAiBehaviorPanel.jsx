import PropTypes from 'prop-types'
import { OrgBehaviorProfilesPanel } from './OrgBehaviorProfilesPanel'
import { OrgCollectionPromptsPanel } from './OrgCollectionPromptsPanel'
import { OrgPromptConfigPanel } from './OrgPromptConfigPanel'

export const OrgAiBehaviorPanel = ({ orgId, readOnly }) => (
  <section className="space-y-4">
    <h2 className="text-base font-semibold text-slate-900">AI Behavior</h2>
    <OrgPromptConfigPanel orgId={orgId} readOnly={readOnly} />
    <OrgBehaviorProfilesPanel orgId={orgId} readOnly={readOnly} />
    <OrgCollectionPromptsPanel orgId={orgId} readOnly={readOnly} />
  </section>
)

OrgAiBehaviorPanel.propTypes = {
  orgId: PropTypes.string,
  readOnly: PropTypes.bool,
}

OrgAiBehaviorPanel.defaultProps = {
  orgId: '',
  readOnly: false,
}
