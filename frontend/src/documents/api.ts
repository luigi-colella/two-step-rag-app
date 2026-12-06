import { skipToken, useQuery } from '@tanstack/react-query'
import {
  api,
  send,
  type DocumentDetails,
  type DocumentSummary,
  type Passage,
  type PendingUpload,
} from '../api/client.ts'

/** What an upload, a Replace or a confirmed Pending Upload leads to. */
export type UploadOutcome =
  | { kind: 'created'; document: DocumentSummary }
  | { kind: 'held'; pendingUpload: PendingUpload }

export const DOCUMENTS_KEY = ['documents'] as const

/** How often the list is read again while a Document is in ingestion. */
export const POLL_INTERVAL_MS = 2000

export function isInIngestion(document: DocumentSummary): boolean {
  return document.status === 'pending' || document.status === 'processing'
}

function fileForm(file: File, keepBoth?: boolean): FormData {
  const form = new FormData()
  form.append('file', file, file.name)
  if (keepBoth === true) {
    form.append('keep_both', 'true')
  }
  return form
}

/** 201 is the new Document; 202 is a Pending Upload whose scripts the user must confirm. */
function uploadOutcome({ data, status }: { data: DocumentSummary | PendingUpload; status: number }): UploadOutcome {
  return status === 202
    ? { kind: 'held', pendingUpload: data as PendingUpload }
    : { kind: 'created', document: data as DocumentSummary }
}

export async function listDocuments(): Promise<DocumentSummary[]> {
  return (await send(api.GET('/api/documents'))).data
}

export async function getDocument(documentId: string): Promise<DocumentDetails> {
  return (await send(api.GET('/api/documents/{document_id}', { params: { path: { document_id: documentId } } })))
    .data
}

export async function getPassage(documentId: string, chunkId: string): Promise<Passage> {
  const path = { document_id: documentId, chunk_id: chunkId }
  return (await send(api.GET('/api/documents/{document_id}/passages/{chunk_id}', { params: { path } }))).data
}

export async function uploadDocument(file: File, { keepBoth = false } = {}): Promise<UploadOutcome> {
  const response = await send(
    api.POST('/api/documents', {
      body: { file, keep_both: keepBoth },
      bodySerializer: () => fileForm(file, keepBoth),
    }),
  )
  return uploadOutcome(response)
}

export async function replaceDocument(documentId: string, file: File): Promise<UploadOutcome> {
  const response = await send(
    api.POST('/api/documents/{document_id}/replace', {
      params: { path: { document_id: documentId } },
      body: { file },
      bodySerializer: () => fileForm(file),
    }),
  )
  return uploadOutcome(response)
}

export async function confirmPendingUpload(pendingUploadId: string): Promise<DocumentSummary> {
  const path = { pending_upload_id: pendingUploadId }
  return (await send(api.POST('/api/pending-uploads/{pending_upload_id}/confirm', { params: { path } }))).data
}

export async function cancelPendingUpload(pendingUploadId: string): Promise<void> {
  const path = { pending_upload_id: pendingUploadId }
  await send(api.DELETE('/api/pending-uploads/{pending_upload_id}', { params: { path } }))
}

export async function deleteDocument(documentId: string): Promise<void> {
  await send(api.DELETE('/api/documents/{document_id}', { params: { path: { document_id: documentId } } }))
}

export async function retryDocument(documentId: string): Promise<DocumentSummary> {
  const path = { document_id: documentId }
  return (await send(api.POST('/api/documents/{document_id}/retry', { params: { path } }))).data
}

export async function retryFailedDocuments(): Promise<string[]> {
  return (await send(api.POST('/api/documents/retry-failed'))).data.document_ids
}

/** Every Document, read again every few seconds while one of them is in ingestion. */
export function useDocuments() {
  return useQuery({
    queryKey: DOCUMENTS_KEY,
    queryFn: listDocuments,
    refetchInterval: (query) => (query.state.data?.some(isInIngestion) === true ? POLL_INTERVAL_MS : false),
  })
}

/** A Document with the number of Answers citing it. */
export function useDocumentDetails(documentId: string) {
  return useQuery({
    queryKey: [...DOCUMENTS_KEY, documentId],
    queryFn: () => getDocument(documentId),
    // Always the current count: it is shown before a deletion.
    staleTime: 0,
    gcTime: 0,
  })
}

/** Where a cited Chunk lies in its Document's text; nothing to read without a Chunk. */
export function usePassage(documentId: string, chunkId: string | null) {
  return useQuery({
    queryKey: [...DOCUMENTS_KEY, documentId, 'passages', chunkId],
    queryFn: chunkId === null ? skipToken : () => getPassage(documentId, chunkId),
  })
}
