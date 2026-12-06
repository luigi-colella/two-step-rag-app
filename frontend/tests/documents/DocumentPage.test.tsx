import createWrapper from '@cloudscape-design/components/test-utils/dom'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, test, vi } from 'vitest'
import { aDocument, FakeApi, refusal } from '../fakeApi.ts'
import { present, renderApp } from '../render.tsx'

const CHUNK = '30000000-0000-4000-8000-000000000001'
const CONTENT = '# Guide\n\nPress <b>Start</b> first.\n\n## Hours\n\nThe office opens at nine.\nIt closes at five.\n'

function libraryWithGuide() {
  const document = aDocument({ title: 'Employee guide', file_name: 'guide.md', status: 'indexed' })
  const api = new FakeApi([document])
  api.contents.set(document.id, CONTENT)
  return { api, document }
}

function textContainer() {
  const containers = createWrapper().findAllContainers()
  return present(containers.find((container) => container.findHeader()?.getElement().textContent === 'Text'))
}

describe('the document view', () => {
  test('shows the details and the text as written, HTML included', async () => {
    const { api, document } = libraryWithGuide()
    renderApp(api, `/documents/${document.id}`)

    expect(await screen.findByRole('heading', { level: 1, name: /Employee guide/ })).toBeInTheDocument()
    expect(screen.getAllByText('guide.md').length).toBeGreaterThan(0)
    expect(screen.getByText('Indexed')).toBeInTheDocument()
    expect(screen.getByText('Press <b>Start</b> first.')).toBeInTheDocument()
    expect(textContainer().getElement().querySelector('b')).toBeNull()
    expect(textContainer().getElement().querySelector('mark')).toBeNull()
    expect(screen.queryByRole('heading', { name: /Front matter/ })).not.toBeInTheDocument()
    expect(screen.queryByText('Cited passage')).not.toBeInTheDocument()
  })

  test('lists the front matter, values that are not text as JSON', async () => {
    const { api, document } = libraryWithGuide()
    api.frontMatter = { owner: 'Operations', tags: ['hr', 'policy'], reviewed: true }
    renderApp(api, `/documents/${document.id}`)

    expect(await screen.findByRole('heading', { name: /Front matter/ })).toBeInTheDocument()
    expect(screen.getByText('Operations')).toBeInTheDocument()
    expect(screen.getByText('["hr","policy"]')).toBeInTheDocument()
    expect(screen.getByText('true')).toBeInTheDocument()
  })

  test('highlights the cited passage under its headings and scrolls to it', async () => {
    const { api, document } = libraryWithGuide()
    const start = CONTENT.indexOf('The office')
    const end = CONTENT.indexOf('five.') + 'five.'.length
    api.passages.set(`${document.id}/${CHUNK}`, { chunk_id: CHUNK, heading_path: 'Guide › Hours', start, end })
    const scrolled = vi.fn()
    Element.prototype.scrollIntoView = scrolled
    renderApp(api, `/documents/${document.id}?passage=${CHUNK}`)

    expect(await screen.findByText('Cited passage')).toBeInTheDocument()
    expect(screen.getByText(/passage an answer cited, under Guide › Hours\./)).toBeInTheDocument()
    const marks = [...textContainer().getElement().querySelectorAll('mark')].map((mark) => mark.textContent)
    expect(marks).toEqual(['The office opens at nine.', 'It closes at five.'])
    expect(scrolled).toHaveBeenCalledTimes(1)
  })

  test('says nothing about headings for a passage that has none', async () => {
    const { api, document } = libraryWithGuide()
    api.passages.set(`${document.id}/${CHUNK}`, { chunk_id: CHUNK, heading_path: '', start: 0, end: 7 })
    Element.prototype.scrollIntoView = vi.fn()
    renderApp(api, `/documents/${document.id}?passage=${CHUNK}`)

    expect(await screen.findByText('The highlighted text is the passage an answer cited.')).toBeInTheDocument()
  })

  test('shows the document when the cited passage cannot be found', async () => {
    const { api, document } = libraryWithGuide()
    renderApp(api, `/documents/${document.id}?passage=${CHUNK}`)

    expect(await screen.findByText('The cited passage cannot be highlighted')).toBeInTheDocument()
    expect(screen.getByText('The cited passage could not be found in this document.')).toBeInTheDocument()
    expect(screen.getByText('Press <b>Start</b> first.')).toBeInTheDocument()
  })

  test('explains a document that could not be loaded', async () => {
    const api = new FakeApi()
    api.on('GET', /^\/api\/documents\/[^/]+$/, () => refusal(404, 'document_not_found', 'This document does not exist.'))
    renderApp(api, '/documents/30000000-0000-4000-8000-000000000009')

    expect(await screen.findByText('The document could not be loaded')).toBeInTheDocument()
    expect(screen.getByText('This document does not exist.')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'Document' })).toBeInTheDocument()
  })

  test('opens from the title of a document in the list', async () => {
    const { api, document } = libraryWithGuide()
    const { wrapper } = renderApp(api, '/documents')

    fireEvent.click(await screen.findByRole('link', { name: 'Employee guide' }))

    await waitFor(() => {
      expect(window.location.pathname).toBe(`/documents/${document.id}`)
    })
    expect(await screen.findByText('Press <b>Start</b> first.')).toBeInTheDocument()
    const navigation = present(wrapper.findSideNavigation())
    expect(navigation.findActiveLink()?.getElement()).toHaveTextContent('Documents')
    expect(within(navigation.getElement()).queryByText('Conversations')).not.toBeInTheDocument()
  })
})
