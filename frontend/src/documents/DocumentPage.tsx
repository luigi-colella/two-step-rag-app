import Alert from '@cloudscape-design/components/alert'
import Box from '@cloudscape-design/components/box'
import Container from '@cloudscape-design/components/container'
import ContentLayout from '@cloudscape-design/components/content-layout'
import Header from '@cloudscape-design/components/header'
import KeyValuePairs from '@cloudscape-design/components/key-value-pairs'
import SpaceBetween from '@cloudscape-design/components/space-between'
import Spinner from '@cloudscape-design/components/spinner'
import { useEffect, useRef, type ReactNode } from 'react'
import { useParams, useSearchParams } from 'react-router'
import type { DocumentDetails, Passage } from '../api/client.ts'
import { errorMessage, formatDateTime, formatSize } from '../format.ts'
import { Shell } from '../layout/Shell.tsx'
import { useDocumentDetails, usePassage } from './api.ts'
import { textLines } from './textLines.ts'
import { DocumentStatus } from './DocumentStatus.tsx'

/** The Document's text as written: Markdown and any HTML are shown as text, never rendered. */
function DocumentText({ content, passage }: { content: string; passage: Passage | null }) {
  const firstHighlight = useRef<HTMLElement>(null)
  useEffect(() => {
    firstHighlight.current?.scrollIntoView({ block: 'center' })
  }, [passage])
  let marked = false
  return (
    <Box>
      {textLines(content, passage).map((segments, lineIndex) => (
        <Box key={lineIndex} display="block">
          {segments.length === 0
            ? ' '
            : segments.map((segment, index) => {
                if (!segment.highlighted) {
                  return segment.text
                }
                const ref = marked ? undefined : firstHighlight
                marked = true
                // Cloudscape has no component for highlighting a span of text, so a plain <mark>
                // is the one exception to the Cloudscape-only rule.
                return (
                  <mark key={index} ref={ref}>
                    {segment.text}
                  </mark>
                )
              })}
        </Box>
      ))}
    </Box>
  )
}

function frontMatterValue(value: unknown): string {
  return typeof value === 'string' ? value : JSON.stringify(value)
}

function Details({ document }: { document: DocumentDetails }) {
  return (
    <Container header={<Header variant="h2">Details</Header>}>
      <KeyValuePairs
        columns={4}
        items={[
          { label: 'File name', value: document.file_name },
          { label: 'Status', value: <DocumentStatus document={document} /> },
          { label: 'Size', value: formatSize(document.size_bytes) },
          { label: 'Uploaded', value: formatDateTime(document.created_at) },
        ]}
      />
    </Container>
  )
}

function FrontMatter({ values }: { values: Record<string, unknown> }) {
  return (
    <Container
      header={
        <Header variant="h2" description="The YAML block at the top of the file. It is not searched by questions.">
          Front matter
        </Header>
      }
    >
      <KeyValuePairs
        columns={2}
        items={Object.entries(values).map(([key, value]) => ({ label: key, value: frontMatterValue(value) }))}
      />
    </Container>
  )
}

/** `/documents/:documentId`: a Document, with the passage `?passage=<chunk id>` highlighted. */
export function DocumentPage() {
  const documentId = String(useParams<'documentId'>().documentId)
  const [searchParams] = useSearchParams()
  const chunkId = searchParams.get('passage')
  const details = useDocumentDetails(documentId)
  const passage = usePassage(documentId, chunkId)

  let content: ReactNode
  if (details.isPending) {
    content = (
      <Box textAlign="center">
        <Spinner size="large" />
      </Box>
    )
  } else if (details.isError) {
    content = (
      <Alert type="error" header="The document could not be loaded">
        {errorMessage(details.error)}
      </Alert>
    )
  } else {
    const document = details.data
    content = (
      <SpaceBetween size="l">
        <Details document={document} />
        {document.front_matter !== null && <FrontMatter values={document.front_matter} />}
        {passage.isError && (
          <Alert type="warning" header="The cited passage cannot be highlighted">
            {errorMessage(passage.error)}
          </Alert>
        )}
        {passage.isSuccess && (
          <Alert type="info" header="Cited passage">
            The highlighted text is the passage an answer cited
            {passage.data.heading_path === '' ? '.' : `, under ${passage.data.heading_path}.`}
          </Alert>
        )}
        <Container header={<Header variant="h2">Text</Header>}>
          <DocumentText content={document.content} passage={passage.data ?? null} />
        </Container>
      </SpaceBetween>
    )
  }

  return (
    <Shell>
      <ContentLayout
        header={
          <Header variant="h1" description={details.data?.file_name}>
            {details.data?.title ?? 'Document'}
          </Header>
        }
      >
        {content}
      </ContentLayout>
    </Shell>
  )
}
