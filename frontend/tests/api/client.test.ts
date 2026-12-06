import { expect, test, vi } from 'vitest'
import { ApiError, api, send } from '../../src/api/client.ts'
import { json, refusal } from '../fakeApi.ts'

function answering(response: Response | Error) {
  vi.stubGlobal('fetch', () => (response instanceof Error ? Promise.reject(response) : Promise.resolve(response)))
  return send(api.GET('/api/documents'))
}

test('returns the data and status of a success', async () => {
  await expect(answering(json([], 200))).resolves.toEqual({ data: [], status: 200 })
})

test("turns the api's refusal into an error with its code, message and Document", async () => {
  const document = { id: 'd1', title: 'Handbook', uploaded_at: '2026-12-06T09:41:00Z' }
  const error = await answering(refusal(409, 'duplicate', 'Same content as Handbook', document)).catch(
    (caught: unknown) => caught,
  )

  expect(error).toBeInstanceOf(ApiError)
  expect(error).toMatchObject({ status: 409, code: 'duplicate', message: 'Same content as Handbook', document })
})

test('keeps no Document when the refusal names none', async () => {
  const response = json({ code: 'rate_limited', message: 'Too many requests.' }, 429)

  await expect(answering(response)).rejects.toMatchObject({ code: 'rate_limited', document: null })
})

test('explains a response that is not a refusal of the api', async () => {
  await expect(answering(new Response('<html>Bad gateway</html>', { status: 502 }))).rejects.toMatchObject({
    status: 502,
    code: 'unexpected_response',
    message: 'The request failed (HTTP 502). Please try again.',
  })
  await expect(answering(json(['not', 'an', 'error body'], 500))).rejects.toMatchObject({ code: 'unexpected_response' })
})

test('explains a body refused by the proxy for its size', async () => {
  await expect(answering(new Response(null, { status: 413 }))).rejects.toMatchObject({
    status: 413,
    message: 'File exceeds 5 MB',
  })
})

test('says when the service cannot be reached', async () => {
  await expect(answering(new TypeError('Failed to fetch'))).rejects.toMatchObject({
    status: 0,
    code: 'unreachable',
    message: 'The service could not be reached. Check your connection and try again.',
  })
})
