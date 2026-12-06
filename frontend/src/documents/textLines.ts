/** A run of characters of one line, inside the highlighted passage or not. */
interface Segment {
  text: string
  highlighted: boolean
}

/**
 * The text cut into lines of segments; the characters from `start` to `end` (code points, as
 * the api counts them) are highlighted.
 */
export function textLines(content: string, span: { start: number; end: number } | null): Segment[][] {
  let line: Segment[] = []
  const lines = [line]
  Array.from(content).forEach((character, index) => {
    if (character === '\n') {
      line = []
      lines.push(line)
      return
    }
    const highlighted = span !== null && index >= span.start && index < span.end
    const last = line.at(-1)
    if (last?.highlighted === highlighted) {
      last.text += character
    } else {
      line.push({ text: character, highlighted })
    }
  })
  return lines
}
