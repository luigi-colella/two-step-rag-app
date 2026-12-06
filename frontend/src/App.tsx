import I18nProvider from '@cloudscape-design/components/i18n'
import messages from '@cloudscape-design/components/i18n/messages/all.en'
import { QueryClientProvider, type QueryClient } from '@tanstack/react-query'
import { lazy, Suspense } from 'react'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { NewConversationPage } from './chat/NewConversationPage.tsx'
import { DocumentPage } from './documents/DocumentPage.tsx'
import { DocumentsPage } from './documents/DocumentsPage.tsx'
import { NotificationsProvider } from './notifications/NotificationsProvider.tsx'
import { NotFoundPage } from './pages/NotFoundPage.tsx'

// The chat page and LangChain's streaming client load only when a conversation is opened.
const ConversationPage = lazy(async () => ({
  default: (await import('./chat/ConversationPage.tsx')).ConversationPage,
}))

export default function App({ queryClient }: { queryClient: QueryClient }) {
  return (
    <I18nProvider locale="en" messages={[messages]}>
      <QueryClientProvider client={queryClient}>
        <NotificationsProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/" element={<Navigate to="/chat" replace />} />
              <Route path="/chat" element={<NewConversationPage />} />
              <Route
                path="/chat/:conversationId"
                element={
                  <Suspense>
                    <ConversationPage />
                  </Suspense>
                }
              />
              <Route path="/documents" element={<DocumentsPage />} />
              <Route path="/documents/:documentId" element={<DocumentPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Routes>
          </BrowserRouter>
        </NotificationsProvider>
      </QueryClientProvider>
    </I18nProvider>
  )
}
