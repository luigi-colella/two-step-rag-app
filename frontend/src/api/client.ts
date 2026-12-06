import createClient from 'openapi-fetch'
import type { components, paths } from './schema.ts'

export type DocumentSummary = components['schemas']['DocumentSummary']
export type DocumentDetails = components['schemas']['DocumentDetails']
export type DocumentStatus = components['schemas']['DocumentStatus']
export type ExistingDocument = components['schemas']['ExistingDocument']
export type PendingUpload = components['schemas']['PendingUploadOut']
export type Passage = components['schemas']['Passage']
export type ConversationSummary = components['schemas']['ConversationSummary']

/** The api's routes, typed from its OpenAPI document. */
export const api = createClient<paths>({
  baseUrl: window.location.origin,
  // Looked up on every call, so that tests can replace the global fetch.
  fetch: (request) => fetch(request),
})

export const UNREACHABLE_MESSAGE = 'The service could not be reached. Check your connection and try again.'

/** The api refuses files over 5 MB itself; Caddy refuses much larger bodies without a body. */
export const TOO_LARGE_MESSAGE = 'File exceeds 5 MB'

/** A request the api refused or could not answer, with a message for the user. */
export class ApiError extends Error {
  readonly status: number
  readonly code: string
  readonly document: ExistingDocument | null

  constructor(status: number, code: string, message: string, document: ExistingDocument | null = null) {
    super(message)
    this.name = 'ApiError'
    this.status = status
    this.code = code
    this.document = document
  }
}

function isErrorBody(body: unknown): body is components['schemas']['ErrorBody'] {
  if (typeof body !== 'object' || body === null) {
    return false
  }
  const { code, message } = body as Record<string, unknown>
  return typeof code === 'string' && typeof message === 'string'
}

/** The api's refusal, or a generic error when the response is not one of its error bodies. */
function refusal(response: Response, body: unknown): ApiError {
  if (isErrorBody(body)) {
    return new ApiError(response.status, body.code, body.message, body.document ?? null)
  }
  if (response.status === 413) {
    return new ApiError(413, 'too_large', TOO_LARGE_MESSAGE)
  }
  return new ApiError(
    response.status,
    'unexpected_response',
    `The request failed (HTTP ${String(response.status)}). Please try again.`,
  )
}

interface Outcome<T> {
  data?: T
  error?: unknown
  response: Response
}

/** Await an api call: its data and status on success, an `ApiError` otherwise. */
export async function send<T>(request: Promise<Outcome<T>>): Promise<{ data: T; status: number }> {
  let outcome: Outcome<T>
  try {
    outcome = await request
  } catch {
    throw new ApiError(0, 'unreachable', UNREACHABLE_MESSAGE)
  }
  const { data, error, response } = outcome
  if (!response.ok) {
    throw refusal(response, error)
  }
  return { data: data as T, status: response.status }
}
