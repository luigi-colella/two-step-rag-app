import { screen } from '@testing-library/react'
import { act } from 'react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

beforeEach(() => {
  vi.resetModules()
})

afterEach(() => {
  document.body.innerHTML = ''
})

test('renders the app into the #root element', async () => {
  document.body.innerHTML = '<div id="root"></div>'

  await act(async () => {
    await import('../src/main.tsx')
  })

  expect(await screen.findByRole('heading', { level: 1 })).toBeInTheDocument()
})

test('fails with a clear error when the #root element is missing', async () => {
  await expect(import('../src/main.tsx')).rejects.toThrow(
    'The page has no #root element to render the app into.',
  )
})
