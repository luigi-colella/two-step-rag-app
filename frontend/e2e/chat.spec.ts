import { expect, test, type APIRequestContext, type Page } from '@playwright/test'
import { deleteDocumentsNamed, uniquePrefix } from './library.ts'

// The stack runs with FAKE_AI_MODELS=true (ADR-0032): a Question whose words are all in a
// Chunk gets the fake model's Supported Answer citing [1]; any other Question is Not found.
const FAKE_ANSWER = 'This answer was written by the fake chat model of the end-to-end tests [1].'

let prefix = ''
/** The Conversations a test started, deleted after it. */
let conversations: string[] = []

/** A word that no other Document contains, so that only this test's Document matches. */
function uniqueWord(): string {
  return Array.from({ length: 10 }, () => String.fromCharCode(97 + Math.floor(Math.random() * 26))).join('')
}

/** Upload a Document through the api and wait until it is indexed; return its id. */
async function indexedDocument(request: APIRequestContext, name: string, text: string): Promise<string> {
  const response = await request.post('/api/documents', {
    multipart: { file: { name, mimeType: 'text/markdown', buffer: Buffer.from(text) } },
  })
  expect(response.status()).toBe(201)
  const { id } = (await response.json()) as { id: string }
  await expect
    .poll(async () => ((await (await request.get(`/api/documents/${id}`)).json()) as { status: string }).status, {
      timeout: 45_000,
    })
    .toBe('indexed')
  return id
}

/** The latest Answer of the conversation. */
function lastAnswer(page: Page) {
  return page.getByRole('group', { name: 'Answer' }).last()
}

/** Ask in the open Conversation, which the test then deletes when it ends. */
async function ask(page: Page, question: string): Promise<void> {
  await page.getByRole('textbox', { name: 'Question' }).fill(question)
  await page.getByRole('button', { name: 'Send question' }).click()
  const conversationId = new URL(page.url()).pathname.split('/').at(-1) ?? ''
  if (!conversations.includes(conversationId)) {
    conversations.push(conversationId)
  }
}

test.beforeEach(() => {
  prefix = uniquePrefix()
  conversations = []
})

test.afterEach(async ({ request }) => {
  for (const conversationId of conversations) {
    // A test may have deleted it already (404).
    expect([204, 404]).toContain((await request.delete(`/api/conversations/${conversationId}`)).status())
  }
  await deleteDocumentsNamed(request, prefix)
})

test('a question is answered with a citation that opens the cited passage', async ({ page, request }) => {
  const word = uniqueWord()
  const passage = `The ${word} office opens at nine.`
  await indexedDocument(request, `${prefix}-hours.md`, `# Opening hours\n\n${passage}\n\n## Holidays\n\nClosed.\n`)
  await page.goto('/')
  await expect(page.getByRole('heading', { level: 1, name: 'New conversation' })).toBeVisible()

  const question = `When does the ${word} office open?`
  await ask(page, question)

  const answer = lastAnswer(page)
  await expect(answer.getByText(FAKE_ANSWER.replace(' [1].', ''))).toBeVisible()
  await expect(answer.getByText('Supported', { exact: true })).toBeVisible()
  await expect(answer.getByText(/Written by fake-chat-model/)).toBeVisible()
  await expect(page.getByRole('navigation').getByRole('link', { name: question })).toBeVisible()

  await page.getByRole('button', { name: '[1]' }).click()
  await expect(page.getByText(passage).first()).toBeVisible()
  await page.getByRole('link', { name: 'Open the passage in its document' }).click()

  await expect(page.getByRole('heading', { level: 1, name: `${prefix}-hours.md` })).toBeVisible()
  await expect(page.getByText('Cited passage')).toBeVisible()
  await expect(page.locator('mark')).toHaveText(passage)
})

test('a question that no document answers is Not found', async ({ page }) => {
  await page.goto('/chat')

  await ask(page, `What is the capital of ${uniqueWord()}?`)

  const answer = lastAnswer(page)
  await expect(answer.getByText('Not found in your documents.')).toBeVisible()
  await expect(answer.getByText('Not found', { exact: true })).toBeVisible()
  await expect(answer.getByText('Your documents do not contain the answer.')).toBeVisible()
})

test('an answer citing a deleted document says so and can be asked again (FM-29)', async ({ page, request }) => {
  const word = uniqueWord()
  const documentId = await indexedDocument(request, `${prefix}-hours.md`, `# Hours\n\nThe ${word} desk opens at ten.\n`)
  await page.goto('/chat')
  const question = `When does the ${word} desk open?`
  await ask(page, question)
  await expect(lastAnswer(page).getByText('Supported', { exact: true })).toBeVisible()

  expect((await request.delete(`/api/documents/${documentId}`)).status()).toBe(204)
  await page.reload()

  const alert = page.getByText('This answer cites a deleted document')
  await expect(alert).toBeVisible()
  await page.getByRole('button', { name: '[1]' }).click()
  await expect(page.getByRole('heading', { name: 'Deleted document' })).toBeVisible()
  await expect(page.getByText(/This document was deleted on .*Its text is no longer available\./)).toBeVisible()

  await page.getByRole('button', { name: 'Ask again with current documents' }).click()

  await expect(page.getByRole('group', { name: 'Your question' }).filter({ hasText: question })).toHaveCount(2)
  await expect(lastAnswer(page).getByText('Not found in your documents.')).toBeVisible()
})

test('a conversation is deleted, and its old link says so (ADR-0036)', async ({ page }) => {
  await page.goto('/chat')
  const question = `What is the capital of ${uniqueWord()}?`
  await ask(page, question)
  await expect(lastAnswer(page).getByText('Not found', { exact: true })).toBeVisible()
  const deletedUrl = page.url()
  const navigation = page.getByRole('navigation')
  await expect(navigation.getByRole('link', { name: question })).toBeVisible()

  await page.getByRole('button', { name: 'Delete', exact: true }).click()
  const dialog = page.getByRole('dialog')
  await expect(dialog.getByText('Delete conversation?')).toBeVisible()
  await dialog.getByRole('button', { name: 'Delete', exact: true }).click()

  await expect(page.getByText(`${question} deleted`)).toBeVisible()
  await expect(page.getByRole('heading', { level: 1, name: 'New conversation' })).toBeVisible()
  expect(page.url()).not.toBe(deletedUrl)
  await expect(navigation.getByRole('link', { name: question })).toHaveCount(0)

  await page.goto(deletedUrl)
  await expect(page.getByRole('heading', { level: 1, name: 'Conversation deleted' })).toBeVisible()
})
