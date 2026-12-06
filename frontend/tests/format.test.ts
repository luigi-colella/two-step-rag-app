import { expect, test } from 'vitest'
import { errorMessage, formatDateTime, formatSize } from '../src/format.ts'

test.each([
  [0, '0 B'],
  [1023, '1023 B'],
  [1024, '1 KB'],
  [1536, '1.5 KB'],
  [5 * 1024 * 1024, '5 MB'],
])('formats %i bytes as %s', (bytes, text) => {
  expect(formatSize(bytes)).toBe(text)
})

test('formats a date and time in the time zone of the user', () => {
  expect(formatDateTime('2026-12-06T09:41:00Z')).toBe('Dec 6, 2026, 9:41 AM')
})

test('gives the message of an error, or the value that was thrown', () => {
  expect(errorMessage(new Error('Refused'))).toBe('Refused')
  expect(errorMessage('Refused')).toBe('Refused')
})
