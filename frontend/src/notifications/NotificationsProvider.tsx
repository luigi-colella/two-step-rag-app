import type { FlashbarProps } from '@cloudscape-design/components/flashbar'
import { useCallback, useMemo, useRef, useState, type ReactNode } from 'react'
import { NotificationsContext, type Notification } from './context.ts'

/** The newest notifications shown; older ones are dropped. */
export const MAX_NOTIFICATIONS = 5

export function NotificationsProvider({ children }: { children: ReactNode }) {
  const [items, setItems] = useState<FlashbarProps.MessageDefinition[]>([])
  const nextId = useRef(0)

  const notify = useCallback((notification: Notification) => {
    nextId.current += 1
    const id = String(nextId.current)
    const dismiss = () => {
      setItems((current) => current.filter((item) => item.id !== id))
    }
    const item: FlashbarProps.MessageDefinition = {
      ...notification,
      id,
      dismissible: true,
      dismissLabel: 'Dismiss',
      onDismiss: dismiss,
    }
    setItems((current) => [item, ...current].slice(0, MAX_NOTIFICATIONS))
  }, [])

  const value = useMemo(() => ({ items, notify }), [items, notify])
  return <NotificationsContext value={value}>{children}</NotificationsContext>
}
