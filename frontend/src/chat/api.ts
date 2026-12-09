import { useQuery } from '@tanstack/react-query'
import { api, ApiError, send, type ConversationSummary } from '../api/client.ts'

export const CONVERSATIONS_KEY = ['conversations'] as const

/** The name of the custom stream event that carries an Answer's status and Citations. */
export const ANSWER_EVENT = 'answer'

export type AnswerStatus = 'supported' | 'unsupported' | 'not_found'

/** A `[n]` marker of an Answer; the Document's fields are `null` once it is deleted. */
export interface CitationInfo {
  marker: number
  chunk_id: string | null
  document_id: string | null
  title: string | null
  heading_path: string | null
  excerpt: string | null
  document_deleted_at: string | null
}

/** The reliability signals of an Answer (ADR-0008), by the id of its message. */
export interface AnswerInfo {
  message_id: string
  status: AnswerStatus | null
  model_name: string | null
  citations: CitationInfo[]
}

/** The values of a thread (a Conversation): its messages, and its Answers' signals. */
export interface ThreadValues {
  messages: unknown[]
  answers?: Record<string, AnswerInfo>
}

export async function listConversations(): Promise<ConversationSummary[]> {
  return (await send(api.GET('/api/conversations'))).data
}

/** The most recently active Conversations. */
export function useConversations() {
  return useQuery({ queryKey: CONVERSATIONS_KEY, queryFn: listConversations })
}

export async function getConversation(conversationId: string): Promise<ConversationSummary> {
  const path = { conversation_id: conversationId }
  return (await send(api.GET('/api/conversations/{conversation_id}', { params: { path } }))).data
}

/** Delete a Conversation; a Question being answered is stopped (ADR-0036). */
export async function deleteConversation(conversationId: string): Promise<void> {
  const path = { conversation_id: conversationId }
  await send(api.DELETE('/api/conversations/{conversation_id}', { params: { path } }))
}

/** Whether the api refused because the Conversation was deleted (ADR-0036). */
export function isDeletedConversation(error: unknown): boolean {
  return error instanceof ApiError && error.code === 'conversation_deleted'
}

/** Retry a failed read up to three times, unless the api answered that it is not found or deleted. */
export function retryUnlessMissing(failures: number, error: unknown): boolean {
  return !(error instanceof ApiError && error.status === 404) && failures < 3
}

/** A Conversation's title and dates: not found until its first Question, refused once deleted. */
export function useConversation(conversationId: string) {
  return useQuery({
    queryKey: [...CONVERSATIONS_KEY, conversationId],
    queryFn: () => getConversation(conversationId),
    retry: retryUnlessMissing,
  })
}

/** A random (version 4) UUID; `crypto.randomUUID` exists only on secure origins. */
export function newConversationId(): string {
  const hex = Array.from(crypto.getRandomValues(new Uint8Array(16)), (byte, index) => {
    // The version (4) and the variant (RFC 9562) bits.
    const marked = index === 6 ? (byte & 0x0f) | 0x40 : index === 8 ? (byte & 0x3f) | 0x80 : byte
    return marked.toString(16).padStart(2, '0')
  }).join('')
  return `${hex.slice(0, 8)}-${hex.slice(8, 12)}-${hex.slice(12, 16)}-${hex.slice(16, 20)}-${hex.slice(20)}`
}

const UUID = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export function isUuid(value: string): boolean {
  return UUID.test(value)
}
