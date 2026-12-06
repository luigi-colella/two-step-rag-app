import '@cloudscape-design/global-styles/index.css'
import { QueryClient } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import App from './App.tsx'

const container = document.getElementById('root')
if (container === null) {
  throw new Error('The page has no #root element to render the app into.')
}

createRoot(container).render(
  <StrictMode>
    <App queryClient={new QueryClient()} />
  </StrictMode>,
)
