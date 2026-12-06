import react from '@vitejs/plugin-react'
import { defineConfig } from 'vitest/config'

// Tests format dates in one time zone, whatever the machine's.
process.env.TZ = 'UTC'

// https://vite.dev/config/
export default defineConfig({
  plugins: [react()],
  server: {
    // `npm run dev` with the compose stack running: the api is published on port 8000.
    proxy: {
      '/api': 'http://localhost:8000',
    },
  },
  test: {
    environment: 'jsdom',
    include: ['tests/**/*.test.{ts,tsx}'],
    setupFiles: ['tests/setup.ts'],
    // The chat page loads on demand: a busy machine (the pre-push gate) can take seconds.
    testTimeout: 20_000,
    coverage: {
      provider: 'v8',
      include: ['src/**/*.{ts,tsx}'],
      reporter: ['text', 'html'],
      thresholds: {
        lines: 100,
        branches: 100,
        functions: 100,
        statements: 100,
      },
    },
  },
})
