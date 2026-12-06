import createWrapper from '@cloudscape-design/components/test-utils/dom'
import { render } from '@testing-library/react'
import { QueryClient } from '@tanstack/react-query'
import { vi } from 'vitest'
import App from '../src/App.tsx'
import type { FakeApi } from './fakeApi.ts'

/** Render the app at `path`, with its requests answered by `api`. */
export function renderApp(api: FakeApi, path = '/documents') {
  vi.stubGlobal('fetch', api.fetch)
  window.history.pushState({}, '', path)
  const queryClient = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  const result = render(<App queryClient={queryClient} />)
  return { ...result, queryClient, wrapper: createWrapper(result.container) }
}

/** A Markdown file as the browser's file input gives it. */
export function markdownFile(name: string, content: string): File {
  return new File([content], name, { type: 'text/markdown' })
}

/** The element a test-utils wrapper found; fails the test when there is none. */
export function present<T>(value: T | null | undefined): T {
  if (value === null || value === undefined) {
    throw new Error('The element is not on the page.')
  }
  return value
}
