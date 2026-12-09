import Box from '@cloudscape-design/components/box'
import Button from '@cloudscape-design/components/button'
import Modal from '@cloudscape-design/components/modal'
import SpaceBetween from '@cloudscape-design/components/space-between'

interface DeleteConversationDialogProps {
  title: string
  /** Whether a Question is being answered: deleting stops it. */
  answering: boolean
  busy: boolean
  onDelete: () => void
  onCancel: () => void
}

/** Confirms the deletion of a Conversation (ADR-0036). */
export function DeleteConversationDialog({ title, answering, busy, onDelete, onCancel }: DeleteConversationDialogProps) {
  return (
    <Modal
      visible
      header="Delete conversation?"
      onDismiss={onCancel}
      footer={
        <Box float="right">
          <SpaceBetween direction="horizontal" size="xs">
            <Button variant="link" onClick={onCancel} disabled={busy}>
              Cancel
            </Button>
            <Button variant="primary" onClick={onDelete} loading={busy}>
              Delete
            </Button>
          </SpaceBetween>
        </Box>
      }
    >
      <SpaceBetween size="s">
        <Box variant="p">
          The questions and answers of <Box variant="strong">{title}</Box> are deleted. This cannot be undone.
        </Box>
        {answering && <Box variant="p">The answer being written is stopped.</Box>}
      </SpaceBetween>
    </Modal>
  )
}
