import { Navigate } from 'react-router'
import { newConversationId } from './api.ts'

/** `/chat` starts a Conversation: its id is chosen here, and the first Question creates it. */
export function NewConversationPage() {
  return <Navigate to={`/chat/${newConversationId()}`} replace />
}
