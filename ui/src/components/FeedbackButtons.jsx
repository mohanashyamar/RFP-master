import PropTypes from 'prop-types'
import { useState } from 'react'
import { toast } from 'sonner'
import { submitFeedback } from '../studio/api'

export const FeedbackButtons = ({
  query,
  answer,
  projectId,
  orgId,
  sources,
  disabled = false,
}) => {
  const [submitted, setSubmitted] = useState(false)

  const handleSubmit = async (rating) => {
    if (!query?.trim() || submitted || disabled) {
      return
    }
    try {
      await submitFeedback({
        rating,
        query,
        answer: answer || undefined,
        project_id: projectId || undefined,
        org_id: orgId || undefined,
        sources: sources || [],
      })
      setSubmitted(true)
      toast.success('Thanks for the feedback')
    } catch (err) {
      toast.error(err?.message || 'Could not save feedback')
    }
  }

  return (
    <div className="mt-3 flex items-center gap-2 text-sm text-muted-foreground">
      <span>Was this helpful?</span>
      <button
        type="button"
        className="rounded border px-2 py-1 hover:bg-muted disabled:opacity-50"
        disabled={submitted || disabled}
        aria-label="Mark answer as helpful"
        onClick={() => handleSubmit(1)}
      >
        Yes
      </button>
      <button
        type="button"
        className="rounded border px-2 py-1 hover:bg-muted disabled:opacity-50"
        disabled={submitted || disabled}
        aria-label="Mark answer as not helpful"
        onClick={() => handleSubmit(-1)}
      >
        No
      </button>
    </div>
  )
}

FeedbackButtons.propTypes = {
  query: PropTypes.string,
  answer: PropTypes.string,
  projectId: PropTypes.string,
  orgId: PropTypes.string,
  sources: PropTypes.arrayOf(PropTypes.string),
  disabled: PropTypes.bool,
}
