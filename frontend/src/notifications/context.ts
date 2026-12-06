import type { FlashbarProps } from '@cloudscape-design/components/flashbar'
import { createContext, useContext, type ReactNode } from 'react'

/** A message shown in the notifications area at the top of the page. */
export interface Notification {
  type: 'success' | 'error' | 'info'
  header?: ReactNode
  content?: ReactNode
}

export interface Notifications {
  items: FlashbarProps.MessageDefinition[]
  notify: (notification: Notification) => void
}

export const NotificationsContext = createContext<Notifications | null>(null)

export function useNotifications(): Notifications {
  const notifications = useContext(NotificationsContext)
  if (notifications === null) {
    throw new Error('useNotifications must be used inside a NotificationsProvider.')
  }
  return notifications
}

/** Show a notification; it stays until the user dismisses it. */
export function useNotify(): Notifications['notify'] {
  return useNotifications().notify
}
