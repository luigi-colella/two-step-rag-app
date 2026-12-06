import Alert from '@cloudscape-design/components/alert'
import Box from '@cloudscape-design/components/box'
import Button from '@cloudscape-design/components/button'
import ButtonDropdown from '@cloudscape-design/components/button-dropdown'
import FileInput from '@cloudscape-design/components/file-input'
import Header from '@cloudscape-design/components/header'
import Link from '@cloudscape-design/components/link'
import SpaceBetween from '@cloudscape-design/components/space-between'
import Table, { type TableProps } from '@cloudscape-design/components/table'
import { useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { useNavigate } from 'react-router'
import { ApiError, type DocumentSummary, type ExistingDocument, type PendingUpload } from '../api/client.ts'
import { errorMessage, formatDateTime, formatSize } from '../format.ts'
import { Shell } from '../layout/Shell.tsx'
import { useNotify } from '../notifications/context.ts'
import {
  DOCUMENTS_KEY,
  cancelPendingUpload,
  confirmPendingUpload,
  deleteDocument,
  replaceDocument,
  retryDocument,
  retryFailedDocuments,
  uploadDocument,
  useDocuments,
  type UploadOutcome,
} from './api.ts'
import { DeleteDialog, DuplicateDialog, MARKDOWN_FILES, NameConflictDialog, ReplaceDialog, ScriptsDialog } from './dialogs.tsx'
import { DocumentStatus } from './DocumentStatus.tsx'
import { DocumentsHelp } from './DocumentsHelp.tsx'

type Dialog =
  | { kind: 'scripts'; pendingUpload: PendingUpload }
  | { kind: 'name-conflict'; file: File; existing: ExistingDocument; message: string }
  | { kind: 'duplicate'; message: string }
  | { kind: 'replace'; document: DocumentSummary }
  | { kind: 'delete'; document: DocumentSummary }

type RowAction = 'retry' | 'replace' | 'delete'

const NOT_RETRYABLE = 'Only failed documents, or documents taking longer than expected, can be retried.'

function documentsQueued(count: number): string {
  if (count === 0) {
    return 'No document had failed.'
  }
  return count === 1 ? '1 document is queued for indexing again.' : `${String(count)} documents are queued for indexing again.`
}

function DocumentLink({ document }: { document: DocumentSummary }) {
  const navigate = useNavigate()
  const href = `/documents/${document.id}`
  return (
    <Link
      href={href}
      onFollow={(event) => {
        event.preventDefault()
        void navigate(href)
      }}
    >
      {document.title}
    </Link>
  )
}

function columns(onAction: (action: RowAction, document: DocumentSummary) => void) {
  const definitions: TableProps.ColumnDefinition<DocumentSummary>[] = [
    {
      id: 'title',
      header: 'Title',
      cell: (document) =>
        document.title === document.file_name ? (
          <DocumentLink document={document} />
        ) : (
          <>
            <Box display="block">
              <DocumentLink document={document} />
            </Box>
            <Box variant="small" color="text-body-secondary">
              {document.file_name}
            </Box>
          </>
        ),
      isRowHeader: true,
    },
    { id: 'status', header: 'Status', cell: (document) => <DocumentStatus document={document} /> },
    { id: 'size', header: 'Size', cell: (document) => formatSize(document.size_bytes) },
    { id: 'uploaded', header: 'Uploaded', cell: (document) => formatDateTime(document.created_at) },
    {
      id: 'actions',
      header: 'Actions',
      cell: (document) => (
        <ButtonDropdown
          variant="icon"
          ariaLabel={`Actions for ${document.title}`}
          expandToViewport
          items={[
            { id: 'retry', text: 'Retry', disabled: !document.retryable, disabledReason: NOT_RETRYABLE },
            { id: 'replace', text: 'Replace' },
            { id: 'delete', text: 'Delete' },
          ]}
          onItemClick={({ detail }) => {
            onAction(detail.id as RowAction, document)
          }}
        />
      ),
    },
  ]
  return definitions
}

/** The Library: upload, list, retry, replace and delete Documents (ADR-0011, ADR-0013). */
export function DocumentsPage() {
  const documents = useDocuments()
  const queryClient = useQueryClient()
  const notify = useNotify()
  const [helpOpen, setHelpOpen] = useState(false)
  const [dialog, setDialog] = useState<Dialog | null>(null)
  const [busy, setBusy] = useState(false)
  const [retryingAll, setRetryingAll] = useState(false)

  const refresh = () => {
    void queryClient.invalidateQueries({ queryKey: DOCUMENTS_KEY })
  }

  /** Run an upload, a Replace or a confirmation, then open the dialog its outcome needs. */
  const runUpload = async (fileName: string, action: () => Promise<UploadOutcome>, file?: File) => {
    setBusy(true)
    try {
      const outcome = await action()
      if (outcome.kind === 'held') {
        setDialog({ kind: 'scripts', pendingUpload: outcome.pendingUpload })
      } else {
        setDialog(null)
        notify({
          type: 'success',
          header: `${outcome.document.title} uploaded`,
          content: 'It is being indexed: questions can find it once its status is Indexed.',
        })
      }
    } catch (error) {
      if (error instanceof ApiError && error.code === 'duplicate') {
        setDialog({ kind: 'duplicate', message: error.message })
      } else if (error instanceof ApiError && error.code === 'name_conflict' && error.document && file) {
        setDialog({ kind: 'name-conflict', file, existing: error.document, message: error.message })
      } else {
        setDialog(null)
        notify({ type: 'error', header: `${fileName} was not uploaded`, content: errorMessage(error) })
      }
    } finally {
      setBusy(false)
      refresh()
    }
  }

  const upload = (file: File) => runUpload(file.name, () => uploadDocument(file), file)

  const cancelUpload = async (pendingUpload: PendingUpload) => {
    setDialog(null)
    try {
      await cancelPendingUpload(pendingUpload.id)
    } catch (error) {
      notify({
        type: 'error',
        header: `The upload of ${pendingUpload.file_name} could not be cancelled`,
        content: `${errorMessage(error)} It is discarded within an hour anyway.`,
      })
    }
  }

  const remove = async (document: DocumentSummary) => {
    setBusy(true)
    try {
      await deleteDocument(document.id)
      notify({ type: 'success', header: `${document.title} deleted` })
    } catch (error) {
      notify({ type: 'error', header: `${document.title} was not deleted`, content: errorMessage(error) })
    } finally {
      setBusy(false)
      setDialog(null)
      refresh()
    }
  }

  const retry = async (document: DocumentSummary) => {
    try {
      await retryDocument(document.id)
      notify({ type: 'success', header: `${document.title} is queued for indexing again` })
    } catch (error) {
      notify({ type: 'error', header: `${document.title} was not retried`, content: errorMessage(error) })
    } finally {
      refresh()
    }
  }

  const retryAll = async () => {
    setRetryingAll(true)
    try {
      const retried = await retryFailedDocuments()
      notify({ type: 'success', header: documentsQueued(retried.length) })
    } catch (error) {
      notify({ type: 'error', header: 'Failed documents were not retried', content: errorMessage(error) })
    } finally {
      setRetryingAll(false)
      refresh()
    }
  }

  const onRowAction = (action: RowAction, document: DocumentSummary) => {
    if (action === 'retry') {
      void retry(document)
    } else {
      setDialog({ kind: action, document })
    }
  }

  const items = documents.data ?? []
  const anyFailed = items.some((document) => document.status === 'failed')

  return (
    <Shell help={<DocumentsHelp />} helpOpen={helpOpen} onHelpChange={setHelpOpen}>
      <SpaceBetween size="m">
        {documents.isError && (
          <Alert
            type="error"
            header="The documents could not be loaded"
            action={
              <Button
                onClick={() => {
                  void documents.refetch()
                }}
              >
                Try again
              </Button>
            }
          >
            {errorMessage(documents.error)}
          </Alert>
        )}
        <Table
          variant="full-page"
          items={items}
          trackBy="id"
          wrapLines
          loading={documents.isPending}
          loadingText="Loading documents"
          columnDefinitions={columns(onRowAction)}
          empty={
            <Box textAlign="center" color="inherit">
              <Box variant="strong">No documents</Box>
              <Box variant="p" color="inherit">
                Upload a Markdown file to ask questions about it.
              </Box>
            </Box>
          }
          header={
            <Header
              variant="h1"
              counter={documents.data && `(${String(items.length)})`}
              info={
                <Link
                  variant="info"
                  onFollow={() => {
                    setHelpOpen(true)
                  }}
                >
                  Info
                </Link>
              }
              description="Every Markdown file in the Library. Questions search all indexed documents."
              actions={
                <SpaceBetween direction="horizontal" size="xs">
                  <Button
                    disabled={!anyFailed}
                    loading={retryingAll}
                    onClick={() => {
                      void retryAll()
                    }}
                  >
                    Retry all failed
                  </Button>
                  <FileInput
                    value={[]}
                    accept={MARKDOWN_FILES}
                    onChange={({ detail }) => {
                      detail.value.forEach((file) => void upload(file))
                    }}
                  >
                    Upload document
                  </FileInput>
                </SpaceBetween>
              }
            >
              Documents
            </Header>
          }
        />
      </SpaceBetween>
      {dialog?.kind === 'scripts' && (
        <ScriptsDialog
          pendingUpload={dialog.pendingUpload}
          busy={busy}
          onContinue={() => {
            const { pendingUpload } = dialog
            void runUpload(pendingUpload.file_name, async () => ({
              kind: 'created',
              document: await confirmPendingUpload(pendingUpload.id),
            }))
          }}
          onCancel={() => {
            void cancelUpload(dialog.pendingUpload)
          }}
        />
      )}
      {dialog?.kind === 'name-conflict' && (
        <NameConflictDialog
          message={dialog.message}
          busy={busy}
          onReplace={() => {
            const { file, existing } = dialog
            void runUpload(file.name, () => replaceDocument(existing.id, file))
          }}
          onKeepBoth={() => {
            const { file } = dialog
            void runUpload(file.name, () => uploadDocument(file, { keepBoth: true }))
          }}
          onCancel={() => {
            setDialog(null)
          }}
        />
      )}
      {dialog?.kind === 'duplicate' && (
        <DuplicateDialog
          message={dialog.message}
          onClose={() => {
            setDialog(null)
          }}
        />
      )}
      {dialog?.kind === 'replace' && (
        <ReplaceDialog
          document={dialog.document}
          busy={busy}
          onReplace={(file) => {
            const { document } = dialog
            void runUpload(file.name, () => replaceDocument(document.id, file))
          }}
          onCancel={() => {
            setDialog(null)
          }}
        />
      )}
      {dialog?.kind === 'delete' && (
        <DeleteDialog
          document={dialog.document}
          busy={busy}
          onDelete={() => {
            void remove(dialog.document)
          }}
          onCancel={() => {
            setDialog(null)
          }}
        />
      )}
    </Shell>
  )
}
