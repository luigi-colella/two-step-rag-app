import { expect, test } from 'vitest'
import { isUuid, newConversationId } from '../../src/chat/api.ts'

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
