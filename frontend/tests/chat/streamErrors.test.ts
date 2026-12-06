import { expect, test } from 'vitest'
import { UNREACHABLE_MESSAGE } from '../../src/api/client.ts'
import { streamErrorMessage } from '../../src/chat/streamErrors.ts'

function httpFailure(status: number, text: string): Error {
  return Object.assign(new Error(`Protocol request failed: ${String(status)}`), { status, text })
}

test('a request that never reached the api says the service could not be reached', () => {
  expect(streamErrorMessage(new TypeError('Failed to fetch'))).toBe(UNREACHABLE_MESSAGE)
})

test('a refused request shows the api message, or the HTTP status otherwise', () => {
  const refusal = JSON.stringify({ code: 'rate_limited', message: 'Too many requests. Please wait 3 seconds.' })

  expect(streamErrorMessage(httpFailure(429, refusal))).toBe('Too many requests. Please wait 3 seconds.')
  expect(streamErrorMessage(httpFailure(502, '<html>Bad gateway</html>'))).toBe(
    'The request failed (HTTP 502). Please try again.',
  )
  expect(streamErrorMessage(httpFailure(500, 'null'))).toBe('The request failed (HTTP 500). Please try again.')
  expect(streamErrorMessage(httpFailure(500, '{"message": 3}'))).toBe(
    'The request failed (HTTP 500). Please try again.',
  )
})

test('a failed run or a refused question shows its own message', () => {
  expect(streamErrorMessage(new Error('The answer took too long. Please ask again.'))).toBe(
    'The answer took too long. Please ask again.',
  )
  expect(streamErrorMessage(Object.assign(new Error('Half a failure'), { status: 500 }))).toBe('Half a failure')
  expect(streamErrorMessage('stopped')).toBe('stopped')
})
