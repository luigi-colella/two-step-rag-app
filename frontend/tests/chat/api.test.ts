import { expect, test } from 'vitest'
import { ApiError } from '../../src/api/client.ts'
import { isUuid, newConversationId, retryUnlessMissing } from '../../src/chat/api.ts'

test('new conversation ids are random version 4 UUIDs', () => {
  const ids = Array.from({ length: 50 }, () => newConversationId())

  for (const id of ids) {
    expect(id).toMatch(/^[0-9a-f]{8}-[0-9a-f]{4}-4[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/)
    expect(isUuid(id)).toBe(true)
  }
  expect(new Set(ids).size).toBe(ids.length)
})

test('only UUIDs are conversation ids', () => {
  expect(isUuid('20000000-0000-4000-8000-00000000000A')).toBe(true)
  expect(isUuid('20000000-0000-4000-8000-0000000000')).toBe(false)
  expect(isUuid('not-a-uuid')).toBe(false)
})

test('a conversation that is not found or deleted is not read again', () => {
  expect(retryUnlessMissing(0, new ApiError(404, 'conversation_deleted', 'This conversation was deleted.'))).toBe(false)
  expect(retryUnlessMissing(0, new ApiError(503, 'database_error', 'Please try again.'))).toBe(true)
  expect(retryUnlessMissing(0, new TypeError('Failed to fetch'))).toBe(true)
  expect(retryUnlessMissing(3, new TypeError('Failed to fetch'))).toBe(false)
})
