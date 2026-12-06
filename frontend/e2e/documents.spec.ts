import { expect, test } from '@playwright/test'
import {
  deleteDocumentsNamed,
  documentDetails,
  documentsNamed,
  rowAction,
  uniquePrefix,
  uniqueText,
  upload,
} from './library.ts'

let prefix = ''

test.beforeEach(async ({ page }) => {
  prefix = uniquePrefix()
  await page.goto('/documents')
  await expect(page.getByRole('heading', { level: 1, name: /Documents/ })).toBeVisible()
})

test.afterEach(async ({ request }) => {
  await deleteDocumentsNamed(request, prefix)
})

test('an uploaded file is listed and leaves ingestion', async ({ page }) => {
  const name = `${prefix}-guide.md`

  await upload(page, name, uniqueText('Guide'))

  await expect(page.getByText(`${name} uploaded`)).toBeVisible()
  const row = page.getByRole('row').filter({ hasText: name })
  await expect(row).toBeVisible()
  // The stack of the end-to-end tests embeds with fake models (ADR-0032).
  await expect(row.getByText('Indexed', { exact: true })).toBeVisible({ timeout: 45_000 })
})

test('a file with Markdown that is not supported yet is rejected with the reason', async ({ page, request }) => {
  const name = `${prefix}-table.md`

  await upload(page, name, '# Prices\n\n| Item | Price |\n| --- | --- |\n| Tea | 2 |\n')

  await expect(page.getByText(`${name} was not uploaded`)).toBeVisible()
  await expect(page.getByText(/not supported yet: table \(line 3\)/)).toBeVisible()
  expect(await documentsNamed(request, prefix)).toEqual([])
})

test('scripts are removed after the user confirms', async ({ page, request }) => {
  const name = `${prefix}-scripts.md`

  await upload(page, name, `${uniqueText('Scripts')}\n<script>alert("hi")</script>\n`)

  const dialog = page.getByRole('dialog', { name: 'Remove scripts?' })
  await expect(dialog.getByText(/This file contains 1 <script> element \(line 5\)/)).toBeVisible()
  await dialog.getByRole('button', { name: 'Continue' }).click()
  await expect(page.getByText(`${name} uploaded`)).toBeVisible()
  const [document] = await documentsNamed(request, prefix)
  expect(document).toBeDefined()
  const details = await documentDetails(request, document?.id ?? '')
  expect(details.content).not.toContain('<script')
})

test('a file with scripts is not stored when the user cancels', async ({ page, request }) => {
  await upload(page, `${prefix}-scripts.md`, `${uniqueText('Scripts')}\n<script>alert("hi")</script>\n`)

  await page.getByRole('dialog', { name: 'Remove scripts?' }).getByRole('button', { name: 'Cancel' }).click()

  await expect(page.getByRole('dialog')).toBeHidden()
  expect(await documentsNamed(request, prefix)).toEqual([])
})

test('a file with the content of a Document is rejected as a duplicate', async ({ page, request }) => {
  const text = uniqueText('Original')
  await upload(page, `${prefix}-original.md`, text)
  await expect(page.getByText(`${prefix}-original.md uploaded`)).toBeVisible()

  await upload(page, `${prefix}-copy.md`, text)

  const dialog = page.getByRole('dialog', { name: 'Duplicate document' })
  await expect(dialog.getByText(`Same content as ${prefix}-original.md`, { exact: false })).toBeVisible()
  await dialog.getByRole('button', { name: 'Close', exact: true }).click()
  expect((await documentsNamed(request, prefix)).map((document) => document.file_name)).toEqual([
    `${prefix}-original.md`,
  ])
})

test('a file with the name of a Document replaces it, or is kept beside it', async ({ page, request }) => {
  const name = `${prefix}-handbook.md`
  await upload(page, name, uniqueText('Handbook 2026'))
  await expect(page.getByText(`${name} uploaded`)).toBeVisible()
  const [original] = await documentsNamed(request, prefix)

  await upload(page, name, uniqueText('Handbook 2027'))
  const conflict = page.getByRole('dialog', { name: 'Document already exists' })
  await expect(conflict.getByText(`A document named ${name} already exists. Replace it?`)).toBeVisible()
  await conflict.getByRole('button', { name: 'Replace' }).click()
  await expect(page.getByRole('dialog')).toBeHidden()
  const afterReplace = await documentsNamed(request, prefix)
  expect(afterReplace).toHaveLength(1)
  expect(afterReplace[0]?.id).not.toBe(original?.id)

  await upload(page, name, uniqueText('Handbook 2028'))
  await page.getByRole('dialog', { name: 'Document already exists' }).getByRole('button', { name: 'Keep both' }).click()
  await expect(page.getByRole('dialog')).toBeHidden()
  await expect.poll(async () => (await documentsNamed(request, prefix)).length).toBe(2)
})

test('Replace on a row explains the consequences and replaces the Document', async ({ page, request }) => {
  const name = `${prefix}-policy.md`
  await upload(page, name, uniqueText('Policy'))
  await expect(page.getByText(`${name} uploaded`)).toBeVisible()

  await rowAction(page, name, 'Replace')
  const dialog = page.getByRole('dialog', { name: `Replace ${name}` })
  await expect(dialog.getByText(/Documents have no versions/)).toBeVisible()
  await dialog
    .locator('input[type="file"]')
    .setInputFiles({ name: `${prefix}-policy-v2.md`, mimeType: 'text/markdown', buffer: Buffer.from(uniqueText('Policy v2')) })
  await dialog.getByRole('button', { name: 'Replace' }).click()

  await expect(page.getByText(`${prefix}-policy-v2.md uploaded`)).toBeVisible()
  expect((await documentsNamed(request, prefix)).map((document) => document.file_name)).toEqual([
    `${prefix}-policy-v2.md`,
  ])
})

test('Delete asks for confirmation, stating how many answers cite the Document', async ({ page, request }) => {
  const name = `${prefix}-notes.md`
  await upload(page, name, uniqueText('Notes'))
  await expect(page.getByText(`${name} uploaded`)).toBeVisible()

  await rowAction(page, name, 'Delete')
  const dialog = page.getByRole('dialog', { name: `Delete ${name}?` })
  await expect(dialog.getByText('0 answers cite it.')).toBeVisible()
  await dialog.getByRole('button', { name: 'Delete' }).click()

  await expect(page.getByText(`${name} deleted`)).toBeVisible()
  await expect(page.getByRole('row').filter({ hasText: name })).toHaveCount(0)
  expect(await documentsNamed(request, prefix)).toEqual([])
})

test('the help panel explains how to update a Document', async ({ page }) => {
  await page.getByText('Info', { exact: true }).click()

  await expect(page.getByRole('heading', { name: 'Updating a document' })).toBeVisible()
})

test('a document opens with its front matter and its text, HTML shown as written', async ({ page }) => {
  const name = `${prefix}-guide.md`
  const marker = uniqueText('Guide').split('\n')[2] ?? ''
  await upload(page, name, `---\ntitle: ${prefix} guide\nowner: Operations\n---\n# Guide\n\nPress <b>Start</b> first.\n\n${marker}\n`)
  await expect(page.getByText(`${prefix} guide uploaded`)).toBeVisible()

  await page.getByRole('link', { name: `${prefix} guide` }).click()

  await expect(page.getByRole('heading', { level: 1, name: `${prefix} guide` })).toBeVisible()
  await expect(page.getByText('Operations')).toBeVisible()
  await expect(page.getByText('Press <b>Start</b> first.')).toBeVisible()
  await expect(page.locator('b')).toHaveCount(0)
})
