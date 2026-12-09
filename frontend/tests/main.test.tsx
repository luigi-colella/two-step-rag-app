import { screen } from '@testing-library/react'
import { act } from 'react'
import { afterEach, beforeEach, expect, test, vi } from 'vitest'

// main.tsx only mounts App into the page. A stand-in App keeps these tests from loading the whole
// application, which took more than 30 seconds on a busy machine; the application itself is
// tested through renderApp.
vi.mock('../src/App.tsx', () => ({ default: () => <h1>Stand-in app</h1> }))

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

  expect(await screen.findByRole('heading', { level: 1, name: 'Stand-in app' })).toBeInTheDocument()
})

test('fails with a clear error when the #root element is missing', async () => {
  await expect(import('../src/main.tsx')).rejects.toThrow('The page has no #root element to render the app into.')
})
