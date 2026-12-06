import Box from '@cloudscape-design/components/box'
import Link from '@cloudscape-design/components/link'
import Popover from '@cloudscape-design/components/popover'
import SpaceBetween from '@cloudscape-design/components/space-between'
import { Fragment, type ReactNode } from 'react'
import { useNavigate } from 'react-router'
import { formatDateTime } from '../format.ts'
import type { CitationInfo } from './api.ts'

/** Citation markers as the model writes them: `[1]`, `[1][3]` (two markers) or `[1, 3]`. */
const MARKERS = /\[(\d+(?:\s*,\s*\d+)*)\]/g

/** What a Citation points to: the cited passage, or the date its Document was deleted. */
export function CitationDetails({ citation }: { citation: CitationInfo }) {
  const navigate = useNavigate()
  if (citation.document_id === null) {
    const deletedAt = citation.document_deleted_at
    return (
      <Box variant="p">
        {deletedAt === null
          ? 'This document was deleted.'
          : `This document was deleted on ${formatDateTime(deletedAt)}.`}{' '}
        Its text is no longer available.
      </Box>
    )
  }
  const passage = citation.chunk_id === null ? '' : `?passage=${citation.chunk_id}`
  const href = `/documents/${citation.document_id}${passage}`
  return (
    <SpaceBetween size="xs">
      {citation.heading_path !== null && citation.heading_path !== '' && (
        <Box variant="small" color="text-body-secondary">
          {citation.heading_path}
        </Box>
      )}
      <Box variant="p">{citation.excerpt}</Box>
      <Link
        href={href}
        onFollow={(event) => {
          event.preventDefault()
          void navigate(href)
        }}
      >
        Open the passage in its document
      </Link>
    </SpaceBetween>
  )
}

/** A `[n]` marker that opens what it cites. */
function CitationMarker({ citation }: { citation: CitationInfo }) {
  return (
    <Popover
      triggerType="text"
      size="large"
      position="top"
      dismissButton={false}
      header={citation.title ?? 'Deleted document'}
      content={<CitationDetails citation={citation} />}
    >
      [{citation.marker}]
    </Popover>
  )
}

/** One line of the Answer, its citation markers turned into popovers. */
function lineWithCitations(line: string, citations: ReadonlyMap<number, CitationInfo>): ReactNode[] {
  const parts: ReactNode[] = []
  let last = 0
  for (const match of line.matchAll(MARKERS)) {
    parts.push(line.slice(last, match.index))
    const numbers = match[0].slice(1, -1).split(',').map((number) => Number(number.trim()))
    for (const number of numbers) {
      const citation = citations.get(number)
      parts.push(
        citation === undefined ? (
          `[${String(number)}]`
        ) : (
          <CitationMarker key={`${String(match.index)}-${String(number)}`} citation={citation} />
        ),
      )
    }
    last = match.index + match[0].length
  }
  parts.push(line.slice(last))
  return parts
}

/** The text of an Answer, by paragraph, with its citations (a marker without one stays text). */
export function AnswerText({ text, citations }: { text: string; citations: readonly CitationInfo[] }) {
  const byMarker = new Map(citations.map((citation) => [citation.marker, citation]))
  const paragraphs = text.split(/\n{2,}/).filter((paragraph) => paragraph.trim() !== '')
  return (
    <>
      {paragraphs.map((paragraph, index) => (
        <Box key={index} variant="p">
          {paragraph.split('\n').map((line, lineIndex) => (
            <Fragment key={lineIndex}>
              {lineIndex > 0 && <br />}
              {lineWithCitations(line, byMarker)}
            </Fragment>
          ))}
        </Box>
      ))}
    </>
  )
}
