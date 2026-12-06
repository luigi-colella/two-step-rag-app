import AppLayout from '@cloudscape-design/components/app-layout'
import Flashbar from '@cloudscape-design/components/flashbar'
import SideNavigation, { type SideNavigationProps } from '@cloudscape-design/components/side-navigation'
import type { ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router'
import { useNotifications } from '../notifications/context.ts'

export const APP_NAME = 'two-step-rag-app'

const NAVIGATION_ITEMS: SideNavigationProps.Item[] = [{ type: 'link', text: 'Documents', href: '/documents' }]

function Navigation() {
  const location = useLocation()
  const navigate = useNavigate()
  return (
    <SideNavigation
      header={{ text: APP_NAME, href: '/' }}
      items={NAVIGATION_ITEMS}
      activeHref={location.pathname}
      onFollow={(event) => {
        event.preventDefault()
        void navigate(event.detail.href)
      }}
    />
  )
}

interface ShellProps {
  children: ReactNode
  /** The page's help panel, shown in the tools drawer. */
  help?: ReactNode
  helpOpen?: boolean
  onHelpChange?: (open: boolean) => void
}

/** The frame of every page: navigation, notifications and the help panel. */
export function Shell({ children, help, helpOpen = false, onHelpChange }: ShellProps) {
  const { items } = useNotifications()
  return (
    <AppLayout
      navigation={<Navigation />}
      notifications={<Flashbar items={items} stackItems />}
      tools={help}
      toolsHide={help === undefined}
      toolsOpen={helpOpen}
      onToolsChange={({ detail }) => onHelpChange?.(detail.open)}
      content={children}
    />
  )
}
