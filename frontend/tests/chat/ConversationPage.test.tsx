import createWrapper from '@cloudscape-design/components/test-utils/dom'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { describe, expect, test } from 'vitest'
import { aCitation, aDeletedCitation } from '../fakeThreads.ts'
import { FakeApi } from '../fakeApi.ts'
import { present, renderApp } from '../render.tsx'

const CONVERSATION = '20000000-0000-4000-8000-000000000001'

function ask(question: string) {
  fireEvent.change(screen.getByRole('textbox', { name: 'Question' }), { target: { value: question } })
  fireEvent.click(screen.getByRole('button', { name: 'Send question' }))
}

function answers() {
  return screen.queryAllByRole('group', { name: 'Answer' })
}

function lastAnswer() {
  return within(present(answers().at(-1)))
}

/** Wait until the last Answer is complete: it shows its status. */
async function answered(status = 'Supported') {
  await waitFor(() => {
    expect(lastAnswer().getByText(status, { exact: true })).toBeInTheDocument()
  })
  return lastAnswer()
}

/** Open the popover of a citation marker; return its header and content. */
async function openCitation(trigger: HTMLElement) {
  fireEvent.click(trigger)
  return waitFor(() => {
    const opened = createWrapper()
      .findAllPopovers()
      .find((popover) => popover.findContent() !== null)
    return {
      header: present(opened?.findHeader()).getElement(),
      content: within(present(opened?.findContent()).getElement()),
    }
  })
}

function conversationOf(api: FakeApi, title: string) {
  api.conversations = [
    { id: CONVERSATION, title, created_at: '2026-12-06T09:00:00Z', updated_at: '2026-12-06T09:05:00Z' },
  ]
}

describe('asking a question', () => {
  test('streams the answer, then shows its status and model, and lists the conversation', async () => {
    const api = new FakeApi()
    api.threads.answerWith({ kind: 'answer', text: 'It opens at nine [1].', citations: [aCitation()] })
    const { wrapper } = renderApp(api, `/chat/${CONVERSATION}`)
    expect(await screen.findByText('Ask a question about your documents')).toBeInTheDocument()
    expect(screen.getByRole('heading', { level: 1, name: 'New conversation' })).toBeInTheDocument()

    conversationOf(api, 'When does the Lisbon office open?')
    ask('  When does the Lisbon office open?  ')

    const answer = await answered()
    expect(answer.getByText(/It opens at nine/)).toBeInTheDocument()
    expect(answer.getByText(/Every citation points to a passage found for this question\./)).toBeInTheDocument()
    expect(answer.getByText(/Written by fake-model: open the citations/)).toBeInTheDocument()
    expect(screen.getByRole('group', { name: 'Your question' })).toHaveTextContent('When does the Lisbon office open?')
    expect(api.threads.asked).toEqual(['When does the Lisbon office open?'])
    expect(screen.getByRole('textbox', { name: 'Question' })).toHaveValue('')
    expect(
      await screen.findByRole('heading', { level: 1, name: 'When does the Lisbon office open?' }),
    ).toBeInTheDocument()
    const navigation = present(wrapper.findSideNavigation())
    expect(navigation.findActiveLink()?.getElement()).toHaveTextContent('When does the Lisbon office open?')
  })

  test('says an answer is being generated, and accepts no other question meanwhile', async () => {
    const api = new FakeApi()
    api.threads.hold()
    renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('Ask a question about your documents')

    ask('When does it open?')

    expect(await screen.findByText('Generating an answer')).toBeInTheDocument()
    fireEvent.change(screen.getByRole('textbox', { name: 'Question' }), { target: { value: 'And on Sunday?' } })
    expect(screen.getByRole('button', { name: 'Send question' })).toBeDisabled()

    api.threads.resume()

    await answered()
    expect(screen.getByRole('button', { name: 'Send question' })).toBeEnabled()
  })

  test('shows the streamed text before the signals of the answer arrive', async () => {
    const api = new FakeApi()
    api.threads.hold('before-signals')
    renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('Ask a question about your documents')

    ask('When does it open?')

    await waitFor(() => {
      expect(lastAnswer().getByText('It opens at nine [1].')).toBeInTheDocument()
    })
    expect(lastAnswer().queryByText('Supported', { exact: true })).not.toBeInTheDocument()

    api.threads.resume()

    await answered()
  })

  test('shows the reason when the answer fails', async () => {
    const api = new FakeApi()
    api.threads.answerWith({ kind: 'fail', error: 'The answer took too long. Please ask again.' })
    renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('Ask a question about your documents')

    ask('When does it open?')

    expect(await screen.findByText('The question was not answered')).toBeInTheDocument()
    expect(screen.getByText('The answer took too long. Please ask again.')).toBeInTheDocument()
  })

  test('shows the reason when the api refuses the question', async () => {
    const api = new FakeApi()
    api.threads.refuseNext('not_supported', 'A question is already being answered in this conversation.')
    renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('Ask a question about your documents')

    ask('When does it open?')

    expect(await screen.findByText('A question is already being answered in this conversation.')).toBeInTheDocument()
  })

  test('refuses empty and too long questions before sending them', async () => {
    const api = new FakeApi()
    renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('Ask a question about your documents')
    const input = screen.getByRole('textbox', { name: 'Question' })
    const send = screen.getByRole('button', { name: 'Send question' })

    fireEvent.change(input, { target: { value: '   ' } })
    expect(send).toBeDisabled()
    fireEvent.keyDown(input, { key: 'Enter' })

    fireEvent.change(input, { target: { value: 'x'.repeat(2001) } })
    expect(screen.getByText('A question can be at most 2,000 characters long.')).toBeInTheDocument()
    expect(send).toBeDisabled()
    fireEvent.keyDown(input, { key: 'Enter' })

    fireEvent.change(input, { target: { value: 'x'.repeat(2000) } })
    expect(screen.queryByText('A question can be at most 2,000 characters long.')).not.toBeInTheDocument()
    expect(send).toBeEnabled()
    expect(api.threads.asked).toEqual([])
  })
})

describe('answers', () => {
  test('show each status with its meaning, and no model when none wrote the answer', async () => {
    const api = new FakeApi()
    api.threads.seed(CONVERSATION, [
      { question: 'Q1', answer: 'Probably at nine.', info: { status: 'unsupported' } },
      { question: 'Q2', answer: 'Not found in your documents.', info: { status: 'not_found', model_name: null } },
      { question: 'Q3', answer: 'Without a status.', info: { status: null } },
    ])
    renderApp(api, `/chat/${CONVERSATION}`)

    expect(await screen.findByText('Probably at nine.')).toBeInTheDocument()
    const [unsupported, notFound, withoutStatus] = answers().map((answer) => within(answer))
    expect(unsupported?.getByText('Unsupported')).toBeInTheDocument()
    expect(unsupported?.getByText(/has no valid citation: check it against your documents/)).toBeInTheDocument()
    expect(notFound?.getByText('Not found', { exact: true })).toBeInTheDocument()
    expect(notFound?.getByText('Your documents do not contain the answer.')).toBeInTheDocument()
    expect(notFound?.queryByText(/Written by/)).not.toBeInTheDocument()
    expect(withoutStatus?.queryByText(/Written by/)).not.toBeInTheDocument()
  })

  test('turn citation markers into popovers and keep paragraphs and line breaks', async () => {
    const api = new FakeApi()
    const first = aCitation({ marker: 1, title: 'Handbook', excerpt: 'Opens at nine.' })
    const third = aCitation({ marker: 3, title: 'Calendar', heading_path: '', excerpt: 'Closed on Sunday.' })
    api.threads.seed(CONVERSATION, [
      {
        question: 'When?',
        answer: 'Opens at nine [1][3].\nClosed on Sunday [1, 3].\n\nSee also [9].',
        info: { citations: [first, third] },
      },
    ])
    renderApp(api, `/chat/${CONVERSATION}`)

    expect(await screen.findByText(/See also \[9\]\./)).toBeInTheDocument()
    const answer = lastAnswer()
    expect(answer.getAllByRole('button', { name: '[1]' })).toHaveLength(2)
    expect(answer.getAllByRole('button', { name: '[3]' })).toHaveLength(2)
    expect(answer.queryByRole('button', { name: '[9]' })).not.toBeInTheDocument()
    expect(answer.getByText(/Opens at nine/).querySelector('br')).not.toBeNull()

    const { header, content } = await openCitation(present(answer.getAllByRole('button', { name: '[3]' })[0]))
    expect(header).toHaveTextContent('Calendar')
    expect(content.getByText('Closed on Sunday.')).toBeInTheDocument()
    expect(content.queryByText('Handbook › Hours')).not.toBeInTheDocument()
  })

  test('open the cited passage in its document from the popover', async () => {
    const api = new FakeApi()
    const citation = aCitation({ title: 'Handbook' })
    api.threads.seed(CONVERSATION, [{ question: 'When?', answer: 'At nine [1].', info: { citations: [citation] } }])
    renderApp(api, `/chat/${CONVERSATION}`)

    const { content } = await openCitation(await screen.findByRole('button', { name: '[1]' }))
    expect(content.getByText('Handbook › Hours')).toBeInTheDocument()
    expect(content.getByText('The Lisbon office opens at nine.')).toBeInTheDocument()
    fireEvent.click(content.getByRole('link', { name: 'Open the passage in its document' }))

    await waitFor(() => {
      expect(window.location.pathname).toBe(`/documents/${String(citation.document_id)}`)
    })
    expect(window.location.search).toBe(`?passage=${String(citation.chunk_id)}`)
  })

  test('link a citation without a Chunk to its whole document', async () => {
    const api = new FakeApi()
    const citation = aCitation({ chunk_id: null, heading_path: null })
    api.threads.seed(CONVERSATION, [{ question: 'When?', answer: 'At nine [1].', info: { citations: [citation] } }])
    renderApp(api, `/chat/${CONVERSATION}`)

    const { content } = await openCitation(await screen.findByRole('button', { name: '[1]' }))
    const link = content.getByRole('link', { name: 'Open the passage in its document' })

    expect(link).toHaveAttribute('href', `/documents/${String(citation.document_id)}`)
  })
})

describe('an answer citing a deleted document (FM-29)', () => {
  test('labels the citation, gives the deletion date, and asks the question again', async () => {
    const api = new FakeApi()
    api.threads.seed(CONVERSATION, [
      { question: 'When does it open?', answer: 'At nine [1].', info: { citations: [aDeletedCitation()] } },
    ])
    api.threads.answerWith({ kind: 'answer', text: 'Not found in your documents.', status: 'not_found', modelName: null })
    renderApp(api, `/chat/${CONVERSATION}`)

    expect(await screen.findByText('This answer cites a deleted document')).toBeInTheDocument()
    const { header, content } = await openCitation(screen.getByRole('button', { name: '[1]' }))
    expect(header).toHaveTextContent('Deleted document')
    expect(
      content.getByText('This document was deleted on Dec 6, 2026, 10:00 AM. Its text is no longer available.'),
    ).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Ask again with current documents' }))

    await answered('Not found')
    expect(api.threads.asked).toEqual(['When does it open?'])
    expect(screen.getAllByRole('group', { name: 'Your question' })).toHaveLength(2)
  })

  test('says the document was deleted when the date is unknown', async () => {
    const api = new FakeApi()
    const citation = aDeletedCitation({ document_deleted_at: null })
    api.threads.seed(CONVERSATION, [{ question: 'When?', answer: 'At nine [1].', info: { citations: [citation] } }])
    renderApp(api, `/chat/${CONVERSATION}`)

    const { content } = await openCitation(await screen.findByRole('button', { name: '[1]' }))

    expect(content.getByText('This document was deleted. Its text is no longer available.')).toBeInTheDocument()
  })
})

describe('the page', () => {
  test('shows a stored conversation with its title', async () => {
    const api = new FakeApi()
    conversationOf(api, 'Opening hours')
    api.threads.seed(CONVERSATION, [{ question: 'When does it open?', answer: 'At nine.' }])
    renderApp(api, `/chat/${CONVERSATION}`)

    expect(await screen.findByRole('heading', { level: 1, name: 'Opening hours' })).toBeInTheDocument()
    expect(await screen.findByText('At nine.')).toBeInTheDocument()
  })

  test('starts a new conversation from the header', async () => {
    const api = new FakeApi()
    api.threads.seed(CONVERSATION, [{ question: 'When does it open?', answer: 'At nine.' }])
    renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('At nine.')

    fireEvent.click(screen.getByRole('button', { name: 'New conversation' }))

    await waitFor(() => {
      expect(window.location.pathname).not.toBe(`/chat/${CONVERSATION}`)
    })
    expect(window.location.pathname).toMatch(/^\/chat\/[0-9a-f-]{36}$/)
    expect(await screen.findByText('Ask a question about your documents')).toBeInTheDocument()
  })

  test('opens the help panel from the Info link', async () => {
    renderApp(new FakeApi(), `/chat/${CONVERSATION}`)

    fireEvent.click(await screen.findByText('Info'))

    expect(await screen.findByRole('heading', { name: 'Answer statuses' })).toBeVisible()
  })

  test('treats a conversation id that is not a UUID as a page that does not exist', () => {
    renderApp(new FakeApi(), '/chat/not-a-conversation')

    expect(screen.getByRole('heading', { level: 1, name: 'Page not found' })).toBeInTheDocument()
  })
})
