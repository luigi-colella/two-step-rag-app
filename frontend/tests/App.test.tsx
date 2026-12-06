import { fireEvent, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { FakeApi } from './fakeApi.ts'
import { renderApp } from './render.tsx'

test('opens the Documents page at the root', async () => {
  renderApp(new FakeApi(), '/')

  expect(await screen.findByRole('heading', { level: 1, name: /Documents/ })).toBeInTheDocument()
  expect(window.location.pathname).toBe('/documents')
})

test('shows a page that does not exist as not found, with a way back', async () => {
  renderApp(new FakeApi(), '/nowhere')

  expect(screen.getByRole('heading', { level: 1, name: 'Page not found' })).toBeInTheDocument()
  fireEvent.click(screen.getByRole('link', { name: 'Go to Documents' }))

  expect(await screen.findByRole('heading', { level: 1, name: /Documents/ })).toBeInTheDocument()
})

test('navigates with the side navigation without reloading the page', async () => {
  const { wrapper } = renderApp(new FakeApi(), '/nowhere')

  const navigation = wrapper.findSideNavigation()
  expect(navigation?.findHeaderLink()?.getElement()).toHaveTextContent('two-step-rag-app')
  fireEvent.click(navigation?.findLinkByHref('/documents')?.getElement() as HTMLElement)

  expect(await screen.findByRole('heading', { level: 1, name: /Documents/ })).toBeInTheDocument()
  expect(wrapper.findSideNavigation()?.findActiveLink()?.getElement()).toHaveTextContent('Documents')
})
