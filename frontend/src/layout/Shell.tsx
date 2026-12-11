import AppLayout from '@cloudscape-design/components/app-layout'
import Flashbar from '@cloudscape-design/components/flashbar'
import SideNavigation, { type SideNavigationProps } from '@cloudscape-design/components/side-navigation'
import type { ReactNode } from 'react'
import { useLocation, useNavigate } from 'react-router'
import type { ConversationSummary } from '../api/client.ts'
import { useConversations } from '../chat/api.ts'
import { useNotifications } from '../notifications/context.ts'

export const APP_NAME = 'base-langchain-rag'

function navigationItems(conversations: readonly ConversationSummary[]): SideNavigationProps.Item[] {
  const items: SideNavigationProps.Item[] = [
    { type: 'link', text: 'New conversation', href: '/chat' },
    { type: 'link', text: 'Documents', href: '/documents' },
  ]
  if (conversations.length > 0) {
    items.push(
      { type: 'divider' },
      {
        type: 'section',
        text: 'Conversations',
        items: conversations.map((conversation) => ({
          type: 'link',
          text: conversation.title,
          href: `/chat/${conversation.id}`,
        })),
      },
    )
  }
  return items
}

/** The link to highlight: a page's own link, else the link of its section. */
function activeHref(pathname: string, conversations: readonly ConversationSummary[]): string {
  if (pathname.startsWith('/documents')) {
    return '/documents'
  }
  return conversations.some((conversation) => pathname === `/chat/${conversation.id}`) ? pathname : '/chat'
}

function Navigation() {
  const location = useLocation()
  const navigate = useNavigate()
  const conversations = useConversations().data ?? []
  return (
    <SideNavigation
      header={{ text: APP_NAME, href: '/' }}
      items={navigationItems(conversations)}
      activeHref={activeHref(location.pathname, conversations)}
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
