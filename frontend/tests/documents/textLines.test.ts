import { expect, test } from 'vitest'
import { textLines } from '../../src/documents/textLines.ts'

test('the text is cut into lines, with no highlight without a span', () => {
  expect(textLines('# Guide\n\nText.', null)).toEqual([
    [{ text: '# Guide', highlighted: false }],
    [],
    [{ text: 'Text.', highlighted: false }],
  ])
})

test('the span is highlighted across lines, counting code points', () => {
  const content = '🙂 Hi.\nThe café\nopens. End.'
  const start = Array.from(content).indexOf('c')
  const end = Array.from(content).indexOf('E') - 1

  expect(textLines(content, { start, end })).toEqual([
    [{ text: '🙂 Hi.', highlighted: false }],
    [
      { text: 'The ', highlighted: false },
      { text: 'café', highlighted: true },
    ],
    [
      { text: 'opens.', highlighted: true },
      { text: ' End.', highlighted: false },
    ],
  ])
})
