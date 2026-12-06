import I18nProvider from '@cloudscape-design/components/i18n'
import messages from '@cloudscape-design/components/i18n/messages/all.en'
import { QueryClientProvider, type QueryClient } from '@tanstack/react-query'
import { BrowserRouter, Navigate, Route, Routes } from 'react-router'
import { DocumentsPage } from './documents/DocumentsPage.tsx'
import { NotificationsProvider } from './notifications/NotificationsProvider.tsx'
import { NotFoundPage } from './pages/NotFoundPage.tsx'

export default function App({ queryClient }: { queryClient: QueryClient }) {
  return (
    <I18nProvider locale="en" messages={[messages]}>
      <QueryClientProvider client={queryClient}>
        <NotificationsProvider>
          <BrowserRouter>
            <Routes>
              <Route path="/" element={<Navigate to="/documents" replace />} />
              <Route path="/documents" element={<DocumentsPage />} />
              <Route path="*" element={<NotFoundPage />} />
            </Routes>
          </BrowserRouter>
        </NotificationsProvider>
      </QueryClientProvider>
    </I18nProvider>
  )
}
