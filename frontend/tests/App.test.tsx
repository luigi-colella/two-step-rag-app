import { fireEvent, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import { FakeApi } from './fakeApi.ts'
import { present, renderApp } from './render.tsx'

test('opens a new conversation at the root', async () => {
  renderApp(new FakeApi(), '/')

  expect(await screen.findByRole('heading', { level: 1, name: 'New conversation' })).toBeInTheDocument()
  expect(window.location.pathname).toMatch(/^\/chat\/[0-9a-f-]{36}$/)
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
  expect(navigation?.findHeaderLink()?.getElement()).toHaveTextContent('base-langchain-rag')
  fireEvent.click(navigation?.findLinkByHref('/documents')?.getElement() as HTMLElement)

  expect(await screen.findByRole('heading', { level: 1, name: /Documents/ })).toBeInTheDocument()
  expect(wrapper.findSideNavigation()?.findActiveLink()?.getElement()).toHaveTextContent('Documents')
})

test('lists the conversations in the side navigation, the open one highlighted', async () => {
  const api = new FakeApi()
  api.conversations = [
    { id: '20000000-0000-4000-8000-000000000001', title: 'Opening hours', created_at: '', updated_at: '' },
    { id: '20000000-0000-4000-8000-000000000002', title: 'Holidays', created_at: '', updated_at: '' },
  ]
  const { wrapper } = renderApp(api, '/chat/20000000-0000-4000-8000-000000000003')

  const navigation = present(wrapper.findSideNavigation())
  expect(await screen.findByRole('link', { name: 'Holidays' })).toHaveAttribute(
    'href',
    '/chat/20000000-0000-4000-8000-000000000002',
  )
  expect(navigation.findActiveLink()?.getElement()).toHaveTextContent('New conversation')

  fireEvent.click(screen.getByRole('link', { name: 'Opening hours' }))

  expect(await screen.findByRole('heading', { level: 1, name: 'Opening hours' })).toBeInTheDocument()
  expect(wrapper.findSideNavigation()?.findActiveLink()?.getElement()).toHaveTextContent('Opening hours')
})
