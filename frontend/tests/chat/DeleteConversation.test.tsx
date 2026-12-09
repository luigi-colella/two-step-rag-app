import createWrapper from '@cloudscape-design/components/test-utils/dom'
import { fireEvent, screen, waitFor, within } from '@testing-library/react'
import { focusManager } from '@tanstack/react-query'
import { describe, expect, test } from 'vitest'
import { FakeApi, refusal } from '../fakeApi.ts'
import { DELETED_MESSAGE } from '../fakeThreads.ts'
import { present, renderApp } from '../render.tsx'

const CONVERSATION = '20000000-0000-4000-8000-000000000002'
const OTHER = '20000000-0000-4000-8000-000000000003'

function stored(api: FakeApi, id = CONVERSATION, title = 'Opening hours') {
  api.conversations = [
    ...api.conversations,
    { id, title, created_at: '2026-12-06T09:00:00Z', updated_at: '2026-12-06T09:05:00Z' },
  ]
  api.threads.seed(id, [{ question: 'When does it open?', answer: 'At nine.' }])
}

function ask(question: string) {
  fireEvent.change(screen.getByRole('textbox', { name: 'Question' }), { target: { value: question } })
  fireEvent.click(screen.getByRole('button', { name: 'Send question' }))
}

function dialog() {
  return present(createWrapper().findModal())
}

/** Open the confirmation dialog from the page header. */
async function confirmDeletion() {
  const button = await screen.findByRole('button', { name: 'Delete' })
  await waitFor(() => {
    expect(button).toBeEnabled()
  })
  fireEvent.click(button)
  return within(dialog().getElement())
}

async function newConversationOpened() {
  await waitFor(() => {
    expect(window.location.pathname).toMatch(/^\/chat\/[0-9a-f-]{36}$/)
  })
  expect(window.location.pathname).not.toBe(`/chat/${CONVERSATION}`)
  expect(await screen.findByText('Ask a question about your documents')).toBeInTheDocument()
}

describe('deleting a conversation', () => {
  test('asks first, then deletes it, opens a new one and drops it from the list', async () => {
    const api = new FakeApi()
    stored(api)
    stored(api, OTHER, 'Parking')
    const { wrapper } = renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('At nine.')

    const confirm = await confirmDeletion()

    expect(confirm.getByText('Delete conversation?')).toBeInTheDocument()
    expect(confirm.getByText('Opening hours')).toBeInTheDocument()
    expect(confirm.queryByText('The answer being written is stopped.')).not.toBeInTheDocument()
    fireEvent.click(confirm.getByRole('button', { name: 'Delete' }))

    await newConversationOpened()
    expect(api.requests('DELETE', new RegExp(`/api/conversations/${CONVERSATION}$`))).toHaveLength(1)
    expect(await screen.findByText('Opening hours deleted')).toBeInTheDocument()
    const navigation = present(wrapper.findSideNavigation()).getElement()
    await waitFor(() => {
      expect(within(navigation).queryByText('Opening hours')).not.toBeInTheDocument()
    })
    expect(within(navigation).getByText('Parking')).toBeInTheDocument()
  })

  test('keeps it when the dialog is cancelled', async () => {
    const api = new FakeApi()
    stored(api)
    renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('At nine.')

    const confirm = await confirmDeletion()
    fireEvent.click(confirm.getByRole('button', { name: 'Cancel' }))

    await waitFor(() => {
      expect(createWrapper().findModal()).toBeNull()
    })
    expect(api.requests('DELETE', /\/api\/conversations\//)).toHaveLength(0)
    expect(screen.getByText('At nine.')).toBeInTheDocument()
  })

  test('is not offered before the first question is asked', async () => {
    renderApp(new FakeApi(), `/chat/${CONVERSATION}`)

    await screen.findByText('Ask a question about your documents')

    expect(screen.getByRole('button', { name: 'Delete' })).toBeDisabled()
  })

  test('stops the answer being written (FM-61)', async () => {
    const api = new FakeApi()
    api.threads.hold()
    renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('Ask a question about your documents')
    ask('When does it open?')
    await screen.findByText('Generating an answer')

    const confirm = await confirmDeletion()

    expect(confirm.getByText('When does it open?')).toBeInTheDocument()
    expect(confirm.getByText('The answer being written is stopped.')).toBeInTheDocument()
    fireEvent.click(confirm.getByRole('button', { name: 'Delete' }))

    await newConversationOpened()
    expect(await screen.findByText('When does it open? deleted')).toBeInTheDocument()
    api.threads.resume()
  })

  test('says so when another tab deleted it first (FM-62)', async () => {
    const api = new FakeApi()
    stored(api)
    api.on('DELETE', /\/api\/conversations\//, () => refusal(404, 'conversation_deleted', DELETED_MESSAGE))
    renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('At nine.')

    fireEvent.click((await confirmDeletion()).getByRole('button', { name: 'Delete' }))

    await newConversationOpened()
    expect(await screen.findByText('This conversation was already deleted')).toBeInTheDocument()
  })

  test('keeps the conversation and gives the reason when the deletion fails', async () => {
    const api = new FakeApi()
    stored(api)
    api.on('DELETE', /\/api\/conversations\//, () =>
      refusal(503, 'database_error', 'The request could not be completed and nothing was changed. Please try again.'),
    )
    renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('At nine.')

    fireEvent.click((await confirmDeletion()).getByRole('button', { name: 'Delete' }))

    expect(await screen.findByText('The conversation was not deleted')).toBeInTheDocument()
    expect(
      screen.getByText('The request could not be completed and nothing was changed. Please try again.'),
    ).toBeInTheDocument()
    await waitFor(() => {
      expect(createWrapper().findModal()).toBeNull()
    })
    expect(window.location.pathname).toBe(`/chat/${CONVERSATION}`)
    expect(screen.getByText('At nine.')).toBeInTheDocument()
  })
})

describe('a deleted conversation', () => {
  test('opened from an old link says it was deleted and offers a new one (FM-63)', async () => {
    const api = new FakeApi()
    stored(api)
    api.threads.delete(CONVERSATION)
    renderApp(api, `/chat/${CONVERSATION}`)

    expect(await screen.findByRole('heading', { level: 1, name: 'Conversation deleted' })).toBeInTheDocument()
    expect(screen.getByText('This conversation was deleted. Its questions and answers no longer exist.')).toBeVisible()

    fireEvent.click(screen.getByRole('button', { name: 'New conversation' }))

    await newConversationOpened()
  })

  test('open in another tab says it was deleted when the tab is shown again (FM-64)', async () => {
    const api = new FakeApi()
    stored(api)
    renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('At nine.')

    api.threads.delete(CONVERSATION)
    focusManager.setFocused(false)
    focusManager.setFocused(true)

    expect(await screen.findByRole('heading', { level: 1, name: 'Conversation deleted' })).toBeInTheDocument()
    focusManager.setFocused(undefined)
  })

  test('open in a stale tab says it was deleted when a question is refused (FM-63)', async () => {
    const api = new FakeApi()
    stored(api)
    renderApp(api, `/chat/${CONVERSATION}`)
    await screen.findByText('At nine.')
    api.threads.delete(CONVERSATION)

    ask('And on Sunday?')

    expect(await screen.findByRole('heading', { level: 1, name: 'Conversation deleted' })).toBeInTheDocument()
  })
})
