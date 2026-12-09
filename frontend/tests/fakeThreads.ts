import type { AnswerInfo, AnswerStatus, CitationInfo } from '../src/chat/api.ts'

/**
 * An in-memory server for the Agent Protocol subset of the api (ADR-0017), enough to drive the
 * chat page through LangChain's real `useStream` and `HttpAgentServerAdapter`: `run.start`
 * commands, the thread's server-sent events after `since`, and the thread state. A run answers
 * with the next scripted outcome, streaming the Answer word by word, like the api does.
 */

interface ProtocolEvent {
  type: 'event'
  method: string
  seq: number
  event_id: string
  params: { namespace: string[]; timestamp: number; data: unknown }
}

interface Command {
  id?: number
  method: string
  params?: { input?: { messages?: { id?: string; content: string }[] } }
}

interface StoredMessage {
  type: 'human' | 'ai'
  id: string
  content: string
}

/** What the next run does: answer, or fail with a message for the user. */
export type Outcome =
  | {
      kind: 'answer'
      text: string
      status?: AnswerStatus
      modelName?: string | null
      citations?: CitationInfo[]
    }
  | { kind: 'fail'; error: string }

interface Thread {
  /** Whether a Question was asked: a stream may wait for a thread that does not exist yet. */
  exists: boolean
  /** Whether it was deleted: only its id is left (ADR-0036). */
  deleted: boolean
  messages: StoredMessage[]
  answers: Record<string, AnswerInfo>
  events: ProtocolEvent[]
  running: boolean
  createdAt: number
  readonly listeners: Set<() => void>
  /** Close the thread's open event streams. */
  readonly closers: Set<() => void>
}

export const DELETED_MESSAGE = 'This conversation was deleted.'

const GRAPH_NAME = 'two-step-rag'

let ids = 0

function newId(): string {
  ids += 1
  return `10000000-0000-4000-8000-${String(ids).padStart(12, '0')}`
}

export function aCitation(overrides: Partial<CitationInfo> = {}): CitationInfo {
  return {
    marker: 1,
    chunk_id: newId(),
    document_id: newId(),
    title: 'Employee handbook',
    heading_path: 'Handbook › Hours',
    excerpt: 'The Lisbon office opens at nine.',
    document_deleted_at: null,
    ...overrides,
  }
}

/** A Citation of a Document deleted after the Answer was written. */
export function aDeletedCitation(overrides: Partial<CitationInfo> = {}): CitationInfo {
  return aCitation({
    document_id: null,
    title: null,
    heading_path: null,
    excerpt: null,
    document_deleted_at: '2026-12-06T10:00:00Z',
    ...overrides,
  })
}

function sse(event: ProtocolEvent): string {
  return `event: message\nid: ${event.event_id}\ndata: ${JSON.stringify(event)}\n\n`
}

function channelOf(event: ProtocolEvent): string {
  if (event.method !== 'custom') {
    return event.method
  }
  const data = event.params.data as { name: string }
  return `custom:${data.name}`
}

function matches(event: ProtocolEvent, channels: readonly string[]): boolean {
  const channel = channelOf(event)
  return (
    channels.length === 0 ||
    channels.includes(channel) ||
    (channel.startsWith('custom:') && channels.includes('custom'))
  )
}

function json(body: unknown, status = 200): Response {
  return new Response(JSON.stringify(body), { status, headers: { 'content-type': 'application/json' } })
}

const NOT_FOUND = { code: 'conversation_not_found', message: 'This conversation does not exist.', document: null }
const DELETED = { code: 'conversation_deleted', message: DELETED_MESSAGE, document: null }

export class FakeThreads {
  readonly threads = new Map<string, Thread>()
  private readonly outcomes: Outcome[] = []
  private refusal: { error: string; message: string } | null = null
  private gate: Promise<void> | null = null
  private gateStage: 'before-text' | 'before-signals' = 'before-text'
  private release: (() => void) | null = null
  readonly asked: string[] = []

  /** The next runs' outcomes, in order; a run without one answers "It opens at nine [1]." */
  answerWith(...outcomes: Outcome[]): void {
    this.outcomes.push(...outcomes)
  }

  /** Refuse the next `run.start` with a protocol error. */
  refuseNext(error: string, message: string): void {
    this.refusal = { error, message }
  }

  /** Stop the next runs before their Answer streams (or before its signals), until `resume()`. */
  hold(stage: 'before-text' | 'before-signals' = 'before-text'): void {
    this.gateStage = stage
    this.gate = new Promise((resolve) => {
      this.release = resolve
    })
  }

  resume(): void {
    this.release?.()
    this.gate = null
  }

  /** A thread with answered Questions, as if asked earlier. */
  seed(threadId: string, turns: { question: string; answer: string; info?: Partial<AnswerInfo> }[]): string[] {
    const thread = this.thread(threadId)
    thread.exists = true
    const answerIds: string[] = []
    for (const turn of turns) {
      const answerId = newId()
      thread.messages.push({ type: 'human', id: newId(), content: turn.question })
      thread.messages.push({ type: 'ai', id: answerId, content: turn.answer })
      thread.answers[answerId] = {
        message_id: answerId,
        status: 'supported',
        model_name: 'fake-model',
        citations: [],
        ...turn.info,
      }
      answerIds.push(answerId)
    }
    thread.createdAt = Date.now() - 1000
    return answerIds
  }

  /** Answer a request to a thread route, or `null` when the path is not one. */
  async handle(request: Request, path: string): Promise<Response | null> {
    const match = /^\/api\/threads\/([^/]+)\/(commands|stream\/events|state|history)$/.exec(path)
    if (match === null) {
      return null
    }
    const [, threadId = '', route] = match
    if (route === 'commands') {
      return this.command(threadId, (await request.json()) as Command)
    }
    const thread = this.thread(threadId)
    if (thread.deleted) {
      return json(DELETED, 404)
    }
    if (route === 'stream/events') {
      const body = (await request.json()) as { channels?: string[]; since?: number }
      return this.stream(thread, body.channels ?? [], body.since ?? 0, request.signal)
    }
    if (!thread.exists) {
      return json(NOT_FOUND, 404)
    }
    if (route === 'state') {
      return json(this.state(threadId, thread))
    }
    return json([this.state(threadId, thread)])
  }

  /** `GET /conversations/{id}`: the Conversation titled after its first Question, or `title`. */
  summary(threadId: string, title?: string): Response {
    const thread = this.thread(threadId)
    if (thread.deleted) {
      return json(DELETED, 404)
    }
    if (!thread.exists && title === undefined) {
      return json(NOT_FOUND, 404)
    }
    const createdAt = new Date(thread.createdAt).toISOString()
    return json({
      id: threadId,
      title: title ?? thread.messages[0]?.content ?? '',
      created_at: createdAt,
      updated_at: createdAt,
    })
  }

  /** `DELETE /conversations/{id}`: stop its run, forget its messages and close its streams. */
  delete(threadId: string): Response {
    const thread = this.thread(threadId)
    if (thread.deleted) {
      return json(DELETED, 404)
    }
    if (!thread.exists) {
      return json(NOT_FOUND, 404)
    }
    Object.assign(thread, { deleted: true, running: false, messages: [], answers: {}, events: [] })
    for (const close of thread.closers) {
      close()
    }
    return new Response(null, { status: 204 })
  }

  private thread(threadId: string): Thread {
    let thread = this.threads.get(threadId)
    if (thread === undefined) {
      thread = {
        exists: false,
        deleted: false,
        messages: [],
        answers: {},
        events: [],
        running: false,
        createdAt: Date.now(),
        listeners: new Set(),
        closers: new Set(),
      }
      this.threads.set(threadId, thread)
    }
    return thread
  }

  private values(thread: Thread, pending: StoredMessage | null = null) {
    const messages = pending === null ? thread.messages : [...thread.messages, pending]
    return { messages: messages.map((message) => ({ ...message })), answers: { ...thread.answers } }
  }

  private state(threadId: string, thread: Thread) {
    const pending = thread.running ? (thread.messages.at(-1) ?? null) : null
    const stored = thread.running ? thread.messages.slice(0, -1) : thread.messages
    return {
      values: this.values({ ...thread, messages: stored }, pending),
      next: thread.running ? [GRAPH_NAME] : [],
      tasks: [],
      checkpoint: { thread_id: threadId, checkpoint_id: null, checkpoint_ns: '' },
      parent_checkpoint: null,
      metadata: {},
      created_at: new Date(thread.createdAt).toISOString(),
    }
  }

  private command(threadId: string, command: Command): Response {
    const id = command.id ?? null
    if (command.method !== 'run.start') {
      return json({ type: 'error', id, error: 'unknown_command', message: 'Unsupported command.' })
    }
    if (this.refusal !== null) {
      const { error, message } = this.refusal
      this.refusal = null
      return json({ type: 'error', id, error, message })
    }
    if (this.thread(threadId).deleted) {
      return json({ type: 'error', id, error: 'invalid_argument', message: DELETED_MESSAGE })
    }
    const asked = command.params?.input?.messages?.at(-1)
    const question: StoredMessage = { type: 'human', id: asked?.id ?? newId(), content: String(asked?.content) }
    this.asked.push(question.content)
    const thread = this.thread(threadId)
    const runId = newId()
    thread.exists = true
    thread.running = true
    thread.createdAt = Date.now()
    this.publish(thread, runId, [
      ['lifecycle', { event: 'running', graph_name: GRAPH_NAME }],
      ['values', this.values(thread, question)],
    ])
    thread.messages.push(question)
    void this.run(thread, runId, this.outcomes.shift() ?? { kind: 'answer', text: 'It opens at nine [1].' })
    return json({ type: 'success', id, result: { run_id: runId } })
  }

  private async run(thread: Thread, runId: string, outcome: Outcome): Promise<void> {
    await new Promise((resolve) => setTimeout(resolve, 10))
    if (outcome.kind === 'fail') {
      thread.messages.pop()
      thread.running = false
      this.publish(thread, runId, [['lifecycle', { event: 'failed', graph_name: GRAPH_NAME, error: outcome.error }]])
      return
    }
    if (this.gate !== null && this.gateStage === 'before-text') {
      await this.gate
    }
    if (thread.deleted) {
      return
    }
    const answerId = newId()
    const words = outcome.text.split(/(?<= )/)
    this.publish(thread, runId, [
      ['messages', { event: 'message-start', role: 'ai', id: answerId }],
      ['messages', { event: 'content-block-start', index: 0, content: { type: 'text', text: '' } }],
    ])
    this.publish(
      thread,
      runId,
      words.map((word) => ['messages', { event: 'content-block-delta', index: 0, delta: { type: 'text-delta', text: word } }]),
    )
    const info: AnswerInfo = {
      message_id: answerId,
      status: outcome.status ?? 'supported',
      model_name: outcome.modelName === undefined ? 'fake-model' : outcome.modelName,
      citations: outcome.citations ?? [],
    }
    if (this.gate !== null && this.gateStage === 'before-signals') {
      await this.gate
    }
    this.publish(thread, runId, [
      ['messages', { event: 'content-block-finish', index: 0, content: { type: 'text', text: outcome.text } }],
      ['messages', { event: 'message-finish' }],
      ['custom', { name: 'answer', payload: info }],
    ])
    thread.messages.push({ type: 'ai', id: answerId, content: outcome.text })
    thread.answers[answerId] = info
    thread.running = false
    thread.createdAt = Date.now()
    this.publish(thread, runId, [
      ['values', this.values(thread)],
      ['lifecycle', { event: 'completed', graph_name: GRAPH_NAME }],
    ])
  }

  private publish(thread: Thread, runId: string, events: [string, unknown][]): void {
    for (const [method, data] of events) {
      const seq = thread.events.length
      const prefix = method === 'lifecycle' ? 'synth:' : ''
      thread.events.push({
        type: 'event',
        method,
        seq,
        event_id: `${prefix}${runId}:${String(seq)}`,
        params: { namespace: [], timestamp: Date.now(), data },
      })
    }
    for (const listener of thread.listeners) {
      listener()
    }
  }

  private stream(thread: Thread, channels: readonly string[], since: number, signal: AbortSignal): Response {
    const encoder = new TextEncoder()
    let sent = since
    let listener: (() => void) | null = null
    const body = new ReadableStream<Uint8Array>({
      start: (controller) => {
        const flush = () => {
          for (const event of thread.events.slice(sent)) {
            if (matches(event, channels)) {
              controller.enqueue(encoder.encode(sse(event)))
            }
          }
          sent = thread.events.length
        }
        listener = flush
        thread.listeners.add(flush)
        const close = () => {
          if (thread.closers.delete(close)) {
            thread.listeners.delete(flush)
            controller.close()
          }
        }
        thread.closers.add(close)
        signal.addEventListener('abort', close)
        flush()
      },
      cancel: () => {
        if (listener !== null) {
          thread.listeners.delete(listener)
        }
      },
    })
    return new Response(body, { status: 200, headers: { 'content-type': 'text/event-stream' } })
  }
}
