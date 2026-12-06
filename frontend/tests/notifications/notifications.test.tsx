import Button from '@cloudscape-design/components/button'
import Flashbar from '@cloudscape-design/components/flashbar'
import createWrapper from '@cloudscape-design/components/test-utils/dom'
import { fireEvent, render, renderHook, screen, waitFor } from '@testing-library/react'
import { expect, test } from 'vitest'
import { useNotifications, useNotify, type Notification } from '../../src/notifications/context.ts'
import { MAX_NOTIFICATIONS, NotificationsProvider } from '../../src/notifications/NotificationsProvider.tsx'
import { present } from '../render.tsx'

/** Shows the notifications, and sends `notifications` when its button is clicked. */
function Notifications({ notifications }: { notifications: Notification[] }) {
  const { items } = useNotifications()
  const notify = useNotify()
  return (
    <>
      <Button
        onClick={() => {
          notifications.forEach(notify)
        }}
      >
        Notify
      </Button>
      <Flashbar items={items} />
    </>
  )
}

function renderNotifications(notifications: Notification[]) {
  render(
    <NotificationsProvider>
      <Notifications notifications={notifications} />
    </NotificationsProvider>,
  )
  fireEvent.click(screen.getByRole('button', { name: 'Notify' }))
}

test('shows the newest notifications first, at most a few', () => {
  renderNotifications(
    Array.from({ length: MAX_NOTIFICATIONS + 1 }, (_, index) => ({
      type: 'info' as const,
      header: `Notification ${String(index + 1)}`,
    })),
  )

  const headers = present(createWrapper().findFlashbar())
    .findItems()
    .map((item) => item.findHeader()?.getElement().textContent)
  expect(headers).toEqual(['Notification 6', 'Notification 5', 'Notification 4', 'Notification 3', 'Notification 2'])
})

test('removes a notification the user dismisses', async () => {
  renderNotifications([
    { type: 'success', header: 'Kept' },
    { type: 'error', header: 'Dismissed' },
  ])

  const [dismissed] = present(createWrapper().findFlashbar()).findItemsByType('error')
  present(present(dismissed).findDismissButton()).click()

  await waitFor(() => {
    expect(screen.queryByText('Dismissed')).not.toBeInTheDocument()
  })
  expect(screen.getByText('Kept')).toBeInTheDocument()
})

test('cannot be used outside the provider', () => {
  expect(() => renderHook(() => useNotify())).toThrow('useNotifications must be used inside a NotificationsProvider.')
})
