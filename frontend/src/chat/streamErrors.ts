import { UNREACHABLE_MESSAGE } from '../api/client.ts'

interface HttpFailure {
  status: number
  text: string
}

function isHttpFailure(error: Error): error is Error & HttpFailure {
  const { status, text } = error as Partial<HttpFailure>
  return typeof status === 'number' && typeof text === 'string'
}

function refusalMessage(text: string): string | null {
  try {
    const body = JSON.parse(text) as unknown
    if (typeof body === 'object' && body !== null && 'message' in body && typeof body.message === 'string') {
      return body.message
    }
  } catch {
    // Not one of the api's refusals (a proxy's error page, for example).
  }
  return null
}

/**
 * A message for the user about a Question that was not answered (FM-57 for the transport).
 *
 * A run that failed, or a refused `run.start`, carries the api's own message. A refused HTTP
 * request carries the api's error body, if any; a request that never reached the api fails with
 * a `TypeError`.
 */
export function streamErrorMessage(error: unknown): string {
  if (error instanceof TypeError) {
    return UNREACHABLE_MESSAGE
  }
  if (!(error instanceof Error)) {
    return String(error)
  }
  if (isHttpFailure(error)) {
    return refusalMessage(error.text) ?? `The request failed (HTTP ${String(error.status)}). Please try again.`
  }
  return error.message
}
