import { render, screen } from '@testing-library/react'
import { expect, test } from 'vitest'
import App from '../src/App.tsx'

test('shows the application name as the page heading', () => {
  render(<App />)

  expect(screen.getByRole('heading', { level: 1, name: 'two-step-rag-app' })).toBeInTheDocument()
})
