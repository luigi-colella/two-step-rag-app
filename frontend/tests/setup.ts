import '@testing-library/jest-dom/vitest'
import { cleanup, configure } from '@testing-library/react'
import { File as NodeFile } from 'node:buffer'
import { afterEach, vi } from 'vitest'

// Vitest hands jsdom's files to Node's fetch as nameless, empty blobs. Tests use Node's File and
// FormData instead, as a browser uses its own; Node's FormData is not a global under jsdom, so it
// is taken from a form read by Node's Response.
const NodeFormData = (await new Response(new URLSearchParams()).formData()).constructor
Object.assign(globalThis, { File: NodeFile, FormData: NodeFormData })

// The chat page is loaded on demand: its first render waits for the module to be imported.
configure({ asyncUtilTimeout: 10_000 })

afterEach(() => {
  cleanup()
  vi.unstubAllGlobals()
})
