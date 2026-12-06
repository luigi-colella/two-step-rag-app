import Box from '@cloudscape-design/components/box'
import StatusIndicator, { type StatusIndicatorProps } from '@cloudscape-design/components/status-indicator'
import type { DocumentStatus as Status, DocumentSummary } from '../api/client.ts'

const STATUSES: Record<Status, { type: StatusIndicatorProps.Type; label: string }> = {
  pending: { type: 'pending', label: 'Pending' },
  processing: { type: 'in-progress', label: 'Processing' },
  indexed: { type: 'success', label: 'Indexed' },
  failed: { type: 'error', label: 'Failed' },
}

/** A Document's status; failed Documents show their reason, stuck ones a warning. */
export function DocumentStatus({ document }: { document: DocumentSummary }) {
  const { type, label } = STATUSES[document.status]
  if (document.status === 'failed') {
    return (
      <>
        <StatusIndicator type={type}>{label}</StatusIndicator>
        <Box variant="small" color="text-body-secondary" display="block">
          {document.failure_reason}
        </Box>
      </>
    )
  }
  if (document.retryable) {
    return <StatusIndicator type="warning">{label}, taking longer than expected</StatusIndicator>
  }
  return <StatusIndicator type={type}>{label}</StatusIndicator>
}
