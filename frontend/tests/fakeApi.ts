import type {
  ConversationSummary,
  DocumentDetails,
  DocumentSummary,
  ExistingDocument,
  Passage,
  PendingUpload,
} from '../src/api/client.ts'
import { FakeThreads } from './fakeThreads.ts'

/** A request the fake api received. */
export interface Received {
  method: string
  path: string
  fileName?: string
  keepBoth?: boolean
}

type Handler = (request: Request) => Response | Promise<Response>

interface Upload {
  fileName: string
  content: string
  keepBoth: boolean
}

export function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
}

export function refusal(status: number, code: string, message: string, document?: ExistingDocument): Response {
  return json({ code, message, document: document ?? null }, status)
}

const NO_CONTENT = () => new Response(null, { status: 204 })

/** The multipart body of an upload; undici in jsdom cannot read files back from FormData. */
async function readUpload(request: Request): Promise<Upload> {
  const body = await request.text()
  const file = /name="file"; filename="([^"]*)"\r\n(?:[^\r\n]+\r\n)*\r\n([\s\S]*?)\r\n--/.exec(body)
  if (file === null) {
    throw new Error('the upload has no file')
  }
  return {
    fileName: file[1] ?? '',
    content: file[2] ?? '',
    keepBoth: body.includes('name="keep_both"\r\n\r\ntrue\r\n'),
  }
}

let ids = 0

function nextId(): string {
  ids += 1
  return `00000000-0000-4000-8000-${String(ids).padStart(12, '0')}`
}

const UPLOADED_AT = '2026-12-06T09:41:00Z'

export function aDocument(overrides: Partial<DocumentSummary> = {}): DocumentSummary {
  const fileName = overrides.file_name ?? 'handbook.md'
  return {
    id: nextId(),
    file_name: fileName,
    title: fileName,
    status: 'indexed',
    failure_reason: null,
    size_bytes: 2048,
    created_at: UPLOADED_AT,
    status_changed_at: UPLOADED_AT,
    retryable: false,
    ...overrides,
  }
}

/**
 * An in-memory Library behind the api's routes, enough to drive the Documents page: uploads
 * with `<script>` become Pending Uploads, same names conflict, same contents are duplicates.
 */
export class FakeApi {
  documents: DocumentSummary[] = []
  readonly contents = new Map<string, string>()
  readonly citingAnswers = new Map<string, number>()
  readonly pendingUploads = new Map<string, PendingUpload & { content: string; replaces: string | null }>()
  readonly received: Received[] = []
  readonly threads = new FakeThreads()
  conversations: ConversationSummary[] = []
  frontMatter: DocumentDetails['front_matter'] = null
  /** Passages by `<document id>/<chunk id>`. */
  readonly passages = new Map<string, Passage>()
  private readonly overrides: { method: string; path: RegExp; handler: Handler; once: boolean }[] = []

  constructor(documents: DocumentSummary[] = []) {
    this.documents = documents
  }

  /** Answer requests to `method` on paths matching `path` with `handler`, once or always. */
  on(method: string, path: RegExp, handler: Handler, { once = false } = {}): void {
    this.overrides.unshift({ method, path, handler, once })
  }

  readonly fetch = async (input: Request | string | URL, init?: RequestInit): Promise<Response> => {
    const request = input instanceof Request ? input : new Request(input, init)
    const path = new URL(request.url).pathname
    const override = this.overrides.find((entry) => entry.method === request.method && entry.path.test(path))
    if (override !== undefined) {
      if (override.once) {
        this.overrides.splice(this.overrides.indexOf(override), 1)
      }
      this.received.push({ method: request.method, path })
      return override.handler(request)
    }
    return this.route(request, path)
  }

  /** The requests received with this method whose path matches. */
  requests(method: string, path: RegExp): Received[] {
    return this.received.filter((entry) => entry.method === method && path.test(entry.path))
  }

  private async route(request: Request, path: string): Promise<Response> {
    const received: Received = { method: request.method, path }
    this.received.push(received)
    const thread = await this.threads.handle(request, path)
    if (thread !== null) {
      return thread
    }
    const [, , collection, id, action, actionId] = path.split('/')
    const key = `${request.method} ${collection ?? ''}${id === undefined ? '' : '/:id'}${action === undefined ? '' : `/${action}`}`
    switch (key) {
      case 'GET conversations':
        return json(this.conversations)
      case 'GET conversations/:id':
        return this.threads.summary(id ?? '', this.conversations.find((summary) => summary.id === id)?.title)
      case 'DELETE conversations/:id': {
        const response = this.threads.delete(id ?? '')
        this.conversations = this.conversations.filter((summary) => summary.id !== id)
        return response
      }
      case 'GET documents/:id/passages':
        return this.passage(id ?? '', actionId ?? '')
      case 'GET documents':
        return json(this.documents)
      case 'POST documents': {
        const upload = await readUpload(request)
        Object.assign(received, { fileName: upload.fileName, keepBoth: upload.keepBoth })
        return this.store(upload, null)
      }
      case 'POST documents/:id':
        if (id === 'retry-failed') {
          return this.retryFailed()
        }
        break
      case 'GET documents/:id':
        return this.details(id ?? '')
      case 'DELETE documents/:id':
        return this.remove(id ?? '')
      case 'POST documents/:id/replace': {
        const upload = await readUpload(request)
        received.fileName = upload.fileName
        if (!this.documents.some((document) => document.id === id)) {
          return refusal(404, 'document_not_found', 'This document does not exist. It may have been deleted.')
        }
        return this.store(upload, id ?? null)
      }
      case 'POST documents/:id/retry':
        return this.retry(id ?? '')
      case 'POST pending-uploads/:id/confirm':
        return this.confirm(id ?? '')
      case 'DELETE pending-uploads/:id':
        return this.pendingUploads.delete(id ?? '')
          ? NO_CONTENT()
          : refusal(404, 'pending_upload_not_found', 'This upload no longer exists, please upload again')
    }
    return json({ detail: 'Not Found' }, 404)
  }

  private existing(document: DocumentSummary): ExistingDocument {
    return { id: document.id, title: document.title, uploaded_at: document.created_at }
  }

  private store(upload: Upload, replaces: string | null): Response {
    const others = this.documents.filter((document) => document.id !== replaces)
    const duplicate = others.find((document) => this.contents.get(document.id) === upload.content.replace(/<script>.*?<\/script>/g, ''))
    if (duplicate !== undefined) {
      return refusal(409, 'duplicate', `Same content as ${duplicate.title}, uploaded on 2026-12-06`, this.existing(duplicate))
    }
    const sameName = others.find((document) => document.file_name === upload.fileName)
    if (sameName !== undefined && replaces === null && !upload.keepBoth) {
      return refusal(
        409,
        'name_conflict',
        `A document named ${upload.fileName} already exists. Replace it?`,
        this.existing(sameName),
      )
    }
    if (upload.content.includes('<script>')) {
      const pendingUpload = {
        id: nextId(),
        file_name: upload.fileName,
        expires_at: '2026-12-06T10:41:00Z',
        replaces_document_id: replaces,
        scripts: [{ start_line: 3, end_line: 3, closed: true }],
        message: 'This file contains 1 <script> element (line 3). It will be removed before upload. Continue?',
      }
      this.pendingUploads.set(pendingUpload.id, { ...pendingUpload, content: upload.content, replaces })
      return json(pendingUpload, 202)
    }
    return json(this.add(upload.fileName, upload.content, replaces), 201)
  }

  private add(fileName: string, content: string, replaces: string | null): DocumentSummary {
    this.documents = this.documents.filter((document) => document.id !== replaces)
    const document = aDocument({ file_name: fileName, status: 'pending', size_bytes: content.length })
    this.documents = [document, ...this.documents]
    this.contents.set(document.id, content)
    return document
  }

  private confirm(id: string): Response {
    const pendingUpload = this.pendingUploads.get(id)
    if (pendingUpload === undefined) {
      return refusal(404, 'pending_upload_not_found', 'This upload no longer exists, please upload again')
    }
    this.pendingUploads.delete(id)
    const content = pendingUpload.content.replace(/<script>.*?<\/script>/g, '')
    return json(this.add(pendingUpload.file_name, content, pendingUpload.replaces), 201)
  }

  private details(id: string): Response {
    const document = this.documents.find((candidate) => candidate.id === id)
    if (document === undefined) {
      return refusal(404, 'document_not_found', 'This document does not exist. It may have been deleted.')
    }
    const details: DocumentDetails = {
      ...document,
      content: this.contents.get(id) ?? '',
      front_matter: this.frontMatter,
      citing_answers: this.citingAnswers.get(id) ?? 0,
    }
    return json(details)
  }

  private passage(documentId: string, chunkId: string): Response {
    if (!this.documents.some((document) => document.id === documentId)) {
      return refusal(404, 'document_not_found', 'This document does not exist. It may have been deleted.')
    }
    const passage = this.passages.get(`${documentId}/${chunkId}`)
    return passage === undefined
      ? refusal(404, 'passage_not_found', 'The cited passage could not be found in this document.')
      : json(passage)
  }

  private remove(id: string): Response {
    const before = this.documents.length
    this.documents = this.documents.filter((document) => document.id !== id)
    return this.documents.length < before
      ? NO_CONTENT()
      : refusal(404, 'document_not_found', 'This document does not exist. It may have been deleted.')
  }

  private retry(id: string): Response {
    const document = this.documents.find((candidate) => candidate.id === id)
    if (document?.retryable !== true) {
      return refusal(409, 'not_retryable', 'Only failed documents, or documents stuck in ingestion, can be retried')
    }
    Object.assign(document, { status: 'pending', failure_reason: null, retryable: false })
    return json(document)
  }

  private retryFailed(): Response {
    const failed = this.documents.filter((document) => document.status === 'failed')
    for (const document of failed) {
      Object.assign(document, { status: 'pending', failure_reason: null, retryable: false })
    }
    return json({ document_ids: failed.map((document) => document.id) })
  }
}
