import { screen } from '@testing-library/react'
import { act } from 'react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'
import { FakeApi } from './fakeApi.ts'

beforeEach(() => {
  vi.resetModules()
  vi.stubGlobal('fetch', new FakeApi().fetch)
  window.history.pushState({}, '', '/documents')
})

afterEach(() => {
  document.body.innerHTML = ''
})

test('renders the app into the #root element', async () => {
  document.body.innerHTML = '<div id="root"></div>'

  await act(async () => {
    await import('../src/main.tsx')
  })

  expect(await screen.findByRole('heading', { level: 1, name: /Documents/ })).toBeInTheDocument()
}, 30_000)

test('fails with a clear error when the #root element is missing', async () => {
  await expect(import('../src/main.tsx')).rejects.toThrow('The page has no #root element to render the app into.')
}, 30_000)
