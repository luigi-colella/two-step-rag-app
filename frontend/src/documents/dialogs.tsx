import Alert from '@cloudscape-design/components/alert'
import Box from '@cloudscape-design/components/box'
import Button from '@cloudscape-design/components/button'
import FileUpload from '@cloudscape-design/components/file-upload'
import FormField from '@cloudscape-design/components/form-field'
import Modal from '@cloudscape-design/components/modal'
import SpaceBetween from '@cloudscape-design/components/space-between'
import Spinner from '@cloudscape-design/components/spinner'
import { useState, type ReactNode } from 'react'
import type { DocumentSummary, PendingUpload } from '../api/client.ts'
import { errorMessage } from '../format.ts'
import { useDocumentDetails } from './api.ts'

export const MARKDOWN_FILES = '.md,.markdown'

function Footer({ children }: { children: ReactNode }) {
  return (
    <Box float="right">
      <SpaceBetween direction="horizontal" size="xs">
        {children}
      </SpaceBetween>
    </Box>
  )
}

interface ScriptsDialogProps {
  pendingUpload: PendingUpload
  busy: boolean
  onContinue: () => void
  onCancel: () => void
}

/** Asks before the `<script>` elements of a Pending Upload are removed (ADR-0013). */
export function ScriptsDialog({ pendingUpload, busy, onContinue, onCancel }: ScriptsDialogProps) {
  return (
    <Modal
      visible
      header="Remove scripts?"
      onDismiss={onCancel}
      footer={
        <Footer>
          <Button variant="link" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button variant="primary" onClick={onContinue} loading={busy}>
            Continue
          </Button>
        </Footer>
      }
    >
      <SpaceBetween size="s">
        <Box variant="p">{pendingUpload.message}</Box>
        <Box variant="p" color="text-body-secondary">
          Nothing is stored until you continue. Cancel discards {pendingUpload.file_name}.
        </Box>
      </SpaceBetween>
    </Modal>
  )
}

interface NameConflictDialogProps {
  message: string
  busy: boolean
  onReplace: () => void
  onKeepBoth: () => void
  onCancel: () => void
}

/** A Document has the uploaded file's name: replace it, or keep both (ADR-0011). */
export function NameConflictDialog({ message, busy, onReplace, onKeepBoth, onCancel }: NameConflictDialogProps) {
  return (
    <Modal
      visible
      header="Document already exists"
      onDismiss={onCancel}
      footer={
        <Footer>
          <Button variant="link" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button onClick={onKeepBoth} disabled={busy}>
            Keep both
          </Button>
          <Button variant="primary" onClick={onReplace} loading={busy}>
            Replace
          </Button>
        </Footer>
      }
    >
      <SpaceBetween size="s">
        <Box variant="p">{message}</Box>
        <Box variant="p" color="text-body-secondary">
          Replace deletes the current document and indexes this file in its place; answers that cited it will show it
          as a deleted document. Keep both adds this file as another document.
        </Box>
      </SpaceBetween>
    </Modal>
  )
}

/** The upload has the same content as a Document, so it was not stored (ADR-0012). */
export function DuplicateDialog({ message, onClose }: { message: string; onClose: () => void }) {
  return (
    <Modal
      visible
      header="Duplicate document"
      onDismiss={onClose}
      footer={
        <Footer>
          <Button variant="primary" onClick={onClose}>
            Close
          </Button>
        </Footer>
      }
    >
      <SpaceBetween size="s">
        <Box variant="p">{message}</Box>
        <Box variant="p" color="text-body-secondary">
          The file was not uploaded: the Library already holds this content.
        </Box>
      </SpaceBetween>
    </Modal>
  )
}

interface ReplaceDialogProps {
  document: DocumentSummary
  busy: boolean
  onReplace: (file: File) => void
  onCancel: () => void
}

/** Explains what Replace does, then takes the new file (ADR-0011). */
export function ReplaceDialog({ document, busy, onReplace, onCancel }: ReplaceDialogProps) {
  const [files, setFiles] = useState<File[]>([])
  const [file] = files
  return (
    <Modal
      visible
      header={`Replace ${document.title}`}
      onDismiss={onCancel}
      footer={
        <Footer>
          <Button variant="link" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          {file === undefined ? (
            <Button variant="primary" disabled>
              Replace
            </Button>
          ) : (
            <Button
              variant="primary"
              loading={busy}
              onClick={() => {
                onReplace(file)
              }}
            >
              Replace
            </Button>
          )}
        </Footer>
      }
    >
      <SpaceBetween size="m">
        <Box variant="p">
          Replacing deletes {document.title} and indexes the new file in its place. Documents have no versions: the
          current text cannot be restored. Answers that cited it will show it as a deleted document.
        </Box>
        <FormField label="New file" constraintText="A Markdown file (.md or .markdown) of at most 5 MB.">
          <FileUpload
            value={files}
            accept={MARKDOWN_FILES}
            onChange={({ detail }) => {
              setFiles(detail.value)
            }}
            showFileSize
          />
        </FormField>
      </SpaceBetween>
    </Modal>
  )
}

interface DeleteDialogProps {
  document: DocumentSummary
  busy: boolean
  onDelete: () => void
  onCancel: () => void
}

function citingAnswers(count: number): string {
  return count === 1 ? '1 answer cites it' : `${String(count)} answers cite it`
}

/** Confirms a deletion, stating how many Answers cite the Document (ADR-0011). */
export function DeleteDialog({ document, busy, onDelete, onCancel }: DeleteDialogProps) {
  const details = useDocumentDetails(document.id)
  let consequence: ReactNode
  if (details.isPending) {
    consequence = <Spinner />
  } else if (details.isError) {
    consequence = (
      <Alert type="warning" header="The number of citing answers could not be read">
        {errorMessage(details.error)}
      </Alert>
    )
  } else {
    consequence = (
      <Box variant="p">
        {citingAnswers(details.data.citing_answers)}
        {details.data.citing_answers === 0
          ? '.'
          : ': the answers stay, and their citations of it will show a deleted document.'}
      </Box>
    )
  }
  return (
    <Modal
      visible
      header={`Delete ${document.title}?`}
      onDismiss={onCancel}
      footer={
        <Footer>
          <Button variant="link" onClick={onCancel} disabled={busy}>
            Cancel
          </Button>
          <Button variant="primary" onClick={onDelete} loading={busy}>
            Delete
          </Button>
        </Footer>
      }
    >
      <SpaceBetween size="s">
        <Box variant="p">
          The document, its passages and the excerpts quoted by past answers are deleted. This cannot be undone.
        </Box>
        {consequence}
      </SpaceBetween>
    </Modal>
  )
}
