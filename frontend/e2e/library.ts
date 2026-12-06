import { expect, type APIRequestContext, type Page } from '@playwright/test'
import { randomUUID } from 'node:crypto'

interface Document {
  id: string
  file_name: string
  title: string
  status: string
  content?: string
}

/** A prefix for the file names of one test, so that tests never see each other's Documents. */
export function uniquePrefix(): string {
  return `e2e-${randomUUID().slice(0, 8)}`
}

/** Markdown text that no other test uploads. */
export function uniqueText(title: string): string {
  return `# ${title}\n\nWritten for the end-to-end test ${randomUUID()}.\n`
}

export async function documentsNamed(request: APIRequestContext, prefix: string): Promise<Document[]> {
  const response = await request.get('/api/documents')
  expect(response.ok()).toBe(true)
  const documents = (await response.json()) as Document[]
  return documents.filter((document) => document.file_name.startsWith(prefix))
}

export async function documentDetails(request: APIRequestContext, id: string): Promise<Document> {
  const response = await request.get(`/api/documents/${id}`)
  expect(response.ok()).toBe(true)
  return (await response.json()) as Document
}

/** Delete the Documents whose file names start with `prefix`. */
export async function deleteDocumentsNamed(request: APIRequestContext, prefix: string): Promise<void> {
  for (const document of await documentsNamed(request, prefix)) {
    await request.delete(`/api/documents/${document.id}`)
  }
}

/** Choose a file in the Upload document button of the Documents page. */
export async function upload(page: Page, name: string, text: string): Promise<void> {
  await page
    .locator('input[type="file"]')
    .setInputFiles({ name, mimeType: 'text/markdown', buffer: Buffer.from(text) })
}

export async function rowAction(page: Page, title: string, action: string): Promise<void> {
  await page.getByRole('button', { name: `Actions for ${title}` }).click()
  await page.getByRole('menuitem', { name: action }).click()
}
