import createWrapper from '@cloudscape-design/components/test-utils/dom'
import { act, fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { POLL_INTERVAL_MS } from '../../src/documents/api.ts'
import { aDocument, FakeApi, json, refusal } from '../fakeApi.ts'
import { markdownFile, present, renderApp } from '../render.tsx'

const SCRIPT = '# Notes\n\n<script>alert(1)</script>\n'

function chooseFile(file: File | null) {
  const input = present(createWrapper().findFileInput()).findNativeInput().getElement()
  fireEvent.change(input, { target: { files: file === null ? [] : [file] } })
}

async function rowAction(title: string, action: string) {
  fireEvent.click(await screen.findByRole('button', { name: `Actions for ${title}` }))
  fireEvent.click(screen.getByRole('menuitem', { name: action }))
}

function table() {
  return within(present(createWrapper().findTable()).getElement())
}

function modalFileInput() {
  return present(present(createWrapper().findModal()).findContent().findFileUpload()).findNativeInput().getElement()
}

function dialog() {
  return within(screen.getByRole('dialog'))
}

async function findNotification(text: string | RegExp) {
  return screen.findByText(text)
}

describe('the list', () => {
  test('shows every Document with its title, status, size and upload date', async () => {
    const api = new FakeApi([
      aDocument({ title: 'Employee handbook', file_name: 'handbook.md', size_bytes: 1536 }),
      aDocument({ file_name: 'pending.md', status: 'pending', size_bytes: 300 }),
      aDocument({ file_name: 'processing.md', status: 'processing', size_bytes: 3 * 1024 * 1024 }),
      aDocument({ file_name: 'failed.md', status: 'failed', failure_reason: 'Gemini refused the text', retryable: true }),
      aDocument({ file_name: 'stuck.md', status: 'pending', retryable: true }),
    ])
    const { wrapper } = renderApp(api)

    expect(await screen.findByText('Employee handbook')).toBeInTheDocument()
    const table = wrapper.findTable()
    expect(table?.findHeaderSlot()?.getElement()).toHaveTextContent('Documents (5)')
    const rows = table?.findRows().map((row) => row.getElement().textContent) ?? []
    expect(rows).toEqual([
      expect.stringMatching(/^Employee handbookhandbook\.mdIndexed1\.5 KBDec 6, 2026/),
      expect.stringMatching(/^pending\.mdPending300 B/),
      expect.stringMatching(/^processing\.mdProcessing3 MB/),
      expect.stringMatching(/^failed\.mdFailedGemini refused the text2 KB/),
      expect.stringMatching(/^stuck\.mdPending, taking longer than expected2 KB/),
    ])
  })

  test('says how to start when the Library is empty', async () => {
    renderApp(new FakeApi())

    expect(await screen.findByText('No documents')).toBeInTheDocument()
    expect(screen.getByText('Upload a Markdown file to ask questions about it.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry all failed' })).toBeDisabled()
  })

  test('explains a list that could not be loaded and loads it again on request', async () => {
    const api = new FakeApi([aDocument({ title: 'Handbook' })])
    api.on('GET', /^\/api\/documents$/, () => refusal(503, 'database_error', 'The request could not be completed.'), {
      once: true,
    })
    renderApp(api)

    expect(await screen.findByText('The documents could not be loaded')).toBeInTheDocument()
    expect(screen.getByText('The request could not be completed.')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Try again' }))

    expect(await screen.findByText('Handbook')).toBeInTheDocument()
    expect(screen.queryByText('The documents could not be loaded')).not.toBeInTheDocument()
  })

  test('reads the list again while a Document is in ingestion, and stops once none is', async () => {
    const document = aDocument({ title: 'Handbook', status: 'processing' })
    const api = new FakeApi([document])
    renderApp(api)
    expect(await table().findByText('Processing')).toBeInTheDocument()
    const reads = () => api.requests('GET', /^\/api\/documents$/).length
    const before = reads()

    document.status = 'indexed'
    await act(() => new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL_MS + 200)))

    expect(await table().findByText('Indexed')).toBeInTheDocument()
    expect(reads()).toBe(before + 1)
    await act(() => new Promise((resolve) => setTimeout(resolve, POLL_INTERVAL_MS + 200)))
    expect(reads()).toBe(before + 1)
  }, 10_000)

  test('opens the help panel from the Info link and closes it', async () => {
    const { wrapper } = renderApp(new FakeApi())

    fireEvent.click(await screen.findByText('Info'))
    expect(await screen.findByRole('heading', { name: 'Updating a document' })).toBeVisible()

    fireEvent.click(present(wrapper.findAppLayout()).findToolsClose().getElement())
    await waitFor(() => {
      expect(present(wrapper.findAppLayout()).findOpenToolsPanel()).toBeNull()
    })
  })
})

describe('uploading', () => {
  test('adds the file to the Library and says it is being indexed', async () => {
    const api = new FakeApi()
    renderApp(api)
    await screen.findByText('No documents')

    chooseFile(markdownFile('guide.md', '# Guide\n'))

    expect(await findNotification('guide.md uploaded')).toBeInTheDocument()
    expect(screen.getByText(/It is being indexed/)).toBeInTheDocument()
    expect(await table().findByText('Pending')).toBeInTheDocument()
    expect(api.requests('POST', /^\/api\/documents$/)).toEqual([
      { method: 'POST', path: '/api/documents', fileName: 'guide.md', keepBoth: false },
    ])
  })

  test('does nothing when no file is chosen', async () => {
    const api = new FakeApi()
    renderApp(api)
    await screen.findByText('No documents')

    chooseFile(null)

    expect(api.requests('POST', /./)).toEqual([])
  })

  test('shows why a file was rejected', async () => {
    const api = new FakeApi()
    const message =
      'This file contains Markdown that is not supported yet: table (line 3). Remove or rewrite these parts and upload the file again.'
    api.on('POST', /^\/api\/documents$/, () => refusal(422, 'unsupported_markdown', message))
    renderApp(api)
    await screen.findByText('No documents')

    chooseFile(markdownFile('table.md', '| a |\n'))

    expect(await findNotification('table.md was not uploaded')).toBeInTheDocument()
    expect(screen.getByText(message)).toBeInTheDocument()
  })

  test('says when the service cannot be reached', async () => {
    const api = new FakeApi()
    api.on('POST', /^\/api\/documents$/, () => Promise.reject(new TypeError('Failed to fetch')))
    renderApp(api)
    await screen.findByText('No documents')

    chooseFile(markdownFile('guide.md', '# Guide\n'))

    expect(await findNotification('guide.md was not uploaded')).toBeInTheDocument()
    expect(screen.getByText('The service could not be reached. Check your connection and try again.')).toBeInTheDocument()
  })

  describe('a file with scripts', () => {
    test('is stored without them once the user continues', async () => {
      const api = new FakeApi()
      renderApp(api)
      await screen.findByText('No documents')

      chooseFile(markdownFile('notes.md', SCRIPT))

      expect(await screen.findByRole('dialog', { name: 'Remove scripts?' })).toBeInTheDocument()
      expect(dialog().getByText(/This file contains 1 <script> element \(line 3\)/)).toBeInTheDocument()
      expect(dialog().getByText(/Cancel discards notes\.md/)).toBeInTheDocument()
      fireEvent.click(dialog().getByRole('button', { name: 'Continue' }))

      expect(await findNotification('notes.md uploaded')).toBeInTheDocument()
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
      expect(api.contents.get(api.documents[0]?.id ?? '')).toBe('# Notes\n\n\n')
    })

    test('is discarded when the user cancels', async () => {
      const api = new FakeApi()
      renderApp(api)
      await screen.findByText('No documents')
      chooseFile(markdownFile('notes.md', SCRIPT))
      await screen.findByRole('dialog', { name: 'Remove scripts?' })

      fireEvent.click(dialog().getByRole('button', { name: 'Cancel' }))

      await waitFor(() => {
        expect(api.pendingUploads.size).toBe(0)
      })
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
      expect(api.documents).toEqual([])
    })

    test('says when the cancellation failed, and that the upload expires anyway', async () => {
      const api = new FakeApi()
      api.on('DELETE', /^\/api\/pending-uploads\//, () => refusal(503, 'database_error', 'Please try again.'))
      renderApp(api)
      await screen.findByText('No documents')
      chooseFile(markdownFile('notes.md', SCRIPT))
      await screen.findByRole('dialog', { name: 'Remove scripts?' })

      fireEvent.click(dialog().getByRole('button', { name: 'Cancel' }))

      expect(await findNotification('The upload of notes.md could not be cancelled')).toBeInTheDocument()
      expect(screen.getByText('Please try again. It is discarded within an hour anyway.')).toBeInTheDocument()
    })

    test('cannot be confirmed once expired', async () => {
      const api = new FakeApi()
      api.on('POST', /\/confirm$/, () => refusal(410, 'pending_upload_expired', 'Upload expired, please upload again'))
      renderApp(api)
      await screen.findByText('No documents')
      chooseFile(markdownFile('notes.md', SCRIPT))
      await screen.findByRole('dialog', { name: 'Remove scripts?' })

      fireEvent.click(dialog().getByRole('button', { name: 'Continue' }))

      expect(await findNotification('notes.md was not uploaded')).toBeInTheDocument()
      expect(screen.getByText('Upload expired, please upload again')).toBeInTheDocument()
      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    })

    test('is a duplicate when its content without scripts is already in the Library', async () => {
      const existing = aDocument({ title: 'Notes' })
      const api = new FakeApi([existing])
      api.contents.set(existing.id, '# Notes\n\n\n')
      renderApp(api)
      await screen.findByText('Notes')

      chooseFile(markdownFile('copy.md', SCRIPT))

      expect(await screen.findByRole('dialog', { name: 'Duplicate document' })).toBeInTheDocument()
      expect(dialog().getByText('Same content as Notes, uploaded on 2026-12-06')).toBeInTheDocument()
    })
  })

  describe('a file with the name of a Document', () => {
    async function conflict(api: FakeApi) {
      renderApp(api)
      await screen.findByText('handbook.md')
      chooseFile(markdownFile('handbook.md', '# New handbook\n'))
      expect(await screen.findByRole('dialog', { name: 'Document already exists' })).toBeInTheDocument()
      expect(dialog().getByText('A document named handbook.md already exists. Replace it?')).toBeInTheDocument()
    }

    test('replaces the Document when the user chooses Replace', async () => {
      const existing = aDocument({ file_name: 'handbook.md' })
      const api = new FakeApi([existing])
      await conflict(api)

      fireEvent.click(dialog().getByRole('button', { name: 'Replace' }))

      expect(await findNotification('handbook.md uploaded')).toBeInTheDocument()
      expect(api.requests('POST', /\/replace$/)).toEqual([
        { method: 'POST', path: `/api/documents/${existing.id}/replace`, fileName: 'handbook.md' },
      ])
      expect(api.documents.map((document) => document.id)).not.toContain(existing.id)
    })

    test('adds another Document when the user chooses Keep both', async () => {
      const api = new FakeApi([aDocument({ file_name: 'handbook.md' })])
      await conflict(api)

      fireEvent.click(dialog().getByRole('button', { name: 'Keep both' }))

      expect(await findNotification('handbook.md uploaded')).toBeInTheDocument()
      expect(api.requests('POST', /^\/api\/documents$/).map((request) => request.keepBoth)).toEqual([false, true])
      expect(api.documents).toHaveLength(2)
    })

    test('uploads nothing when the user cancels', async () => {
      const api = new FakeApi([aDocument({ file_name: 'handbook.md' })])
      await conflict(api)

      fireEvent.click(dialog().getByRole('button', { name: 'Cancel' }))

      expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
      expect(api.documents).toHaveLength(1)
    })
  })

  test('refuses a file with the content of a Document, naming it', async () => {
    const existing = aDocument({ title: 'Handbook' })
    const api = new FakeApi([existing])
    api.contents.set(existing.id, '# Handbook\n')
    renderApp(api)
    await screen.findByText('Handbook')

    chooseFile(markdownFile('copy.md', '# Handbook\n'))

    expect(await screen.findByRole('dialog', { name: 'Duplicate document' })).toBeInTheDocument()
    expect(dialog().getByText('Same content as Handbook, uploaded on 2026-12-06')).toBeInTheDocument()
    fireEvent.click(dialog().getByRole('button', { name: 'Close' }))
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  test('reports a name conflict it cannot resolve as a refusal', async () => {
    const api = new FakeApi()
    api.on('POST', /\/confirm$/, () => refusal(409, 'name_conflict', 'A document named notes.md already exists.'))
    renderApp(api)
    await screen.findByText('No documents')
    chooseFile(markdownFile('notes.md', SCRIPT))
    await screen.findByRole('dialog', { name: 'Remove scripts?' })

    fireEvent.click(dialog().getByRole('button', { name: 'Continue' }))

    expect(await findNotification('notes.md was not uploaded')).toBeInTheDocument()
    expect(screen.getByText('A document named notes.md already exists.')).toBeInTheDocument()
  })
})

describe('replacing', () => {
  test('explains the consequences, then replaces the Document with the chosen file', async () => {
    const existing = aDocument({ title: 'Handbook' })
    const api = new FakeApi([existing])
    renderApp(api)

    await rowAction('Handbook', 'Replace')

    expect(screen.getByRole('dialog', { name: 'Replace Handbook' })).toBeInTheDocument()
    expect(dialog().getByText(/Documents have no versions/)).toBeInTheDocument()
    const replace = dialog().getByRole('button', { name: 'Replace' })
    expect(replace).toBeDisabled()
    fireEvent.change(modalFileInput(), { target: { files: [markdownFile('handbook-2027.md', '# 2027\n')] } })
    fireEvent.click(dialog().getByRole('button', { name: 'Replace' }))

    expect(await findNotification('handbook-2027.md uploaded')).toBeInTheDocument()
    expect(await screen.findByText('handbook-2027.md')).toBeInTheDocument()
    expect(screen.queryByText('Handbook')).not.toBeInTheDocument()
  })

  test('asks about scripts in the new file', async () => {
    const existing = aDocument({ title: 'Handbook' })
    const api = new FakeApi([existing])
    renderApp(api)
    await rowAction('Handbook', 'Replace')
    fireEvent.change(modalFileInput(), { target: { files: [markdownFile('handbook.md', SCRIPT)] } })

    fireEvent.click(dialog().getByRole('button', { name: 'Replace' }))
    expect(await screen.findByRole('dialog', { name: 'Remove scripts?' })).toBeInTheDocument()
    fireEvent.click(dialog().getByRole('button', { name: 'Continue' }))

    expect(await findNotification('handbook.md uploaded')).toBeInTheDocument()
    expect(api.documents.map((document) => document.id)).not.toContain(existing.id)
  })

  test('closes without changes when cancelled', async () => {
    const api = new FakeApi([aDocument({ title: 'Handbook' })])
    renderApp(api)
    await rowAction('Handbook', 'Replace')

    fireEvent.click(dialog().getByRole('button', { name: 'Cancel' }))

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(api.requests('POST', /\/replace$/)).toEqual([])
  })
})

describe('deleting', () => {
  test.each([
    [0, '0 answers cite it.'],
    [1, '1 answer cites it: the answers stay, and their citations of it will show a deleted document.'],
    [3, '3 answers cite it: the answers stay, and their citations of it will show a deleted document.'],
  ])('states how many answers cite the Document (%i)', async (count, consequence) => {
    const document = aDocument({ title: 'Handbook' })
    const api = new FakeApi([document])
    api.citingAnswers.set(document.id, count)
    renderApp(api)

    await rowAction('Handbook', 'Delete')

    expect(screen.getByRole('dialog', { name: 'Delete Handbook?' })).toBeInTheDocument()
    expect(await dialog().findByText(consequence)).toBeInTheDocument()
  })

  test('deletes the Document once confirmed', async () => {
    const api = new FakeApi([aDocument({ title: 'Handbook' })])
    renderApp(api)
    await rowAction('Handbook', 'Delete')
    await dialog().findByText('0 answers cite it.')

    fireEvent.click(dialog().getByRole('button', { name: 'Delete' }))

    expect(await findNotification('Handbook deleted')).toBeInTheDocument()
    expect(await screen.findByText('No documents')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })

  test('can still delete when the number of citing answers cannot be read', async () => {
    const api = new FakeApi([aDocument({ title: 'Handbook' })])
    api.on('GET', /^\/api\/documents\/[^/]+$/, () => json('<html>Bad gateway</html>', 502))
    renderApp(api)
    await rowAction('Handbook', 'Delete')

    expect(await dialog().findByText('The number of citing answers could not be read')).toBeInTheDocument()
    expect(dialog().getByText('The request failed (HTTP 502). Please try again.')).toBeInTheDocument()
    fireEvent.click(dialog().getByRole('button', { name: 'Delete' }))

    expect(await findNotification('Handbook deleted')).toBeInTheDocument()
  })

  test('says when the deletion failed', async () => {
    const api = new FakeApi([aDocument({ title: 'Handbook' })])
    api.on('DELETE', /^\/api\/documents\//, () => refusal(503, 'database_error', 'Nothing was changed.'))
    renderApp(api)
    await rowAction('Handbook', 'Delete')

    fireEvent.click(dialog().getByRole('button', { name: 'Delete' }))

    expect(await findNotification('Handbook was not deleted')).toBeInTheDocument()
    expect(screen.getByText('Nothing was changed.')).toBeInTheDocument()
    expect(screen.getByText('Handbook')).toBeInTheDocument()
  })

  test('keeps the Document when cancelled', async () => {
    const api = new FakeApi([aDocument({ title: 'Handbook' })])
    renderApp(api)
    await rowAction('Handbook', 'Delete')

    fireEvent.click(dialog().getByRole('button', { name: 'Cancel' }))

    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(api.requests('DELETE', /./)).toEqual([])
  })
})

describe('retrying', () => {
  test('queues a failed Document again', async () => {
    const api = new FakeApi([aDocument({ title: 'Handbook', status: 'failed', failure_reason: 'Refused', retryable: true })])
    renderApp(api)

    await rowAction('Handbook', 'Retry')

    expect(await findNotification('Handbook is queued for indexing again')).toBeInTheDocument()
    expect(await table().findByText('Pending')).toBeInTheDocument()
  })

  test('offers Retry only for failed or stuck Documents', async () => {
    renderApp(new FakeApi([aDocument({ title: 'Handbook' })]))

    fireEvent.click(await screen.findByRole('button', { name: 'Actions for Handbook' }))

    expect(screen.getByRole('menuitem', { name: 'Retry' })).toHaveAttribute('aria-disabled', 'true')
  })

  test('says when a Document could not be retried', async () => {
    const api = new FakeApi([aDocument({ title: 'Handbook', status: 'failed', retryable: true })])
    api.on('POST', /\/retry$/, () => refusal(503, 'ingest_not_queued', 'The document could not be queued for indexing, please try again'))
    renderApp(api)

    await rowAction('Handbook', 'Retry')

    expect(await findNotification('Handbook was not retried')).toBeInTheDocument()
    expect(screen.getByText('The document could not be queued for indexing, please try again')).toBeInTheDocument()
  })

  test.each([
    [1, '1 document is queued for indexing again.'],
    [2, '2 documents are queued for indexing again.'],
  ])('queues every failed Document again (%i)', async (count, message) => {
    const failed = Array.from({ length: count }, (_, index) =>
      aDocument({ file_name: `failed-${String(index)}.md`, status: 'failed', retryable: true }),
    )
    const api = new FakeApi([...failed, aDocument({ title: 'Indexed' })])
    renderApp(api)
    await screen.findByText('failed-0.md')

    fireEvent.click(screen.getByRole('button', { name: 'Retry all failed' }))

    expect(await findNotification(message)).toBeInTheDocument()
    expect(api.documents.filter((document) => document.status === 'pending')).toHaveLength(count)
  })

  test('says when no Document had failed any more', async () => {
    const api = new FakeApi([aDocument({ title: 'Handbook', status: 'failed', retryable: true })])
    api.on('POST', /\/retry-failed$/, () => json({ document_ids: [] }))
    renderApp(api)
    await screen.findByText('Handbook')

    fireEvent.click(screen.getByRole('button', { name: 'Retry all failed' }))

    expect(await findNotification('No document had failed.')).toBeInTheDocument()
  })

  test('says when failed Documents could not be retried', async () => {
    const api = new FakeApi([aDocument({ title: 'Handbook', status: 'failed', retryable: true })])
    api.on('POST', /\/retry-failed$/, () => refusal(429, 'rate_limited', 'Too many requests. Please wait 5 seconds and try again.'))
    renderApp(api)
    await screen.findByText('Handbook')

    fireEvent.click(screen.getByRole('button', { name: 'Retry all failed' }))

    expect(await findNotification('Failed documents were not retried')).toBeInTheDocument()
    expect(screen.getByText('Too many requests. Please wait 5 seconds and try again.')).toBeInTheDocument()
  })
})
