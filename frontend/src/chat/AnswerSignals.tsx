import Box from '@cloudscape-design/components/box'
import SpaceBetween from '@cloudscape-design/components/space-between'
import StatusIndicator, { type StatusIndicatorProps } from '@cloudscape-design/components/status-indicator'
import type { AnswerInfo, AnswerStatus } from './api.ts'

const STATUSES: Record<AnswerStatus, { type: StatusIndicatorProps.Type; label: string; meaning: string }> = {
  supported: {
    type: 'success',
    label: 'Supported',
    meaning: 'Every citation points to a passage found for this question.',
  },
  unsupported: {
    type: 'warning',
    label: 'Unsupported',
    meaning: 'This answer has no valid citation: check it against your documents before relying on it.',
  },
  not_found: {
    type: 'info',
    label: 'Not found',
    meaning: 'Your documents do not contain the answer.',
  },
}

/** The Answer Status, its meaning and the model that wrote the Answer (ADR-0008). */
export function AnswerSignals({ answer }: { answer: AnswerInfo }) {
  if (answer.status === null) {
    return null
  }
  const { type, label, meaning } = STATUSES[answer.status]
  return (
    <SpaceBetween size="xxs">
      <StatusIndicator type={type}>{label}</StatusIndicator>
      <Box variant="small" color="text-body-secondary">
        {meaning}
        {answer.model_name !== null &&
          ` Written by ${answer.model_name}: open the citations to check the passages it used.`}
      </Box>
    </SpaceBetween>
  )
}
