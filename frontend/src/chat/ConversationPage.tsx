import Avatar from '@cloudscape-design/chat-components/avatar'
import ChatBubble from '@cloudscape-design/chat-components/chat-bubble'
import Alert from '@cloudscape-design/components/alert'
import Box from '@cloudscape-design/components/box'
import Button from '@cloudscape-design/components/button'
import Container from '@cloudscape-design/components/container'
import ContentLayout from '@cloudscape-design/components/content-layout'
import FormField from '@cloudscape-design/components/form-field'
import Header from '@cloudscape-design/components/header'
import Link from '@cloudscape-design/components/link'
import PromptInput from '@cloudscape-design/components/prompt-input'
import SpaceBetween from '@cloudscape-design/components/space-between'
import Spinner from '@cloudscape-design/components/spinner'
import type { BaseMessage } from '@langchain/core/messages'
import { HttpAgentServerAdapter, useExtension, useStream } from '@langchain/react'
import { useQueryClient } from '@tanstack/react-query'
import { useEffect, useMemo, useState, type ReactNode } from 'react'
import { useNavigate, useParams } from 'react-router'
import { errorMessage } from '../format.ts'
import { Shell } from '../layout/Shell.tsx'
import { useNotify } from '../notifications/context.ts'
import { NotFoundPage } from '../pages/NotFoundPage.tsx'
import {
  ANSWER_EVENT,
  CONVERSATIONS_KEY,
  deleteConversation,
  isDeletedConversation,
  isUuid,
  useConversation,
  type AnswerInfo,
  type ThreadValues,
} from './api.ts'
import { AnswerSignals } from './AnswerSignals.tsx'
import { AnswerText } from './AnswerText.tsx'
import { ChatHelp } from './ChatHelp.tsx'
import { DeleteConversationDialog } from './DeleteConversationDialog.tsx'
import { streamErrorMessage } from './streamErrors.ts'

/** Characters a Question may have (FM-53). */
const MAX_QUESTION_LENGTH = 2000

const NEW_CONVERSATION_TITLE = 'New conversation'

/** `/chat/:conversationId`: one Conversation, streamed from its thread (ADR-0017). */
export function ConversationPage() {
  const { conversationId } = useParams<'conversationId'>()
  if (!isUuid(String(conversationId))) {
    return <NotFoundPage />
  }
  return <Conversation key={conversationId} conversationId={String(conversationId)} />
}

function QuestionBubble({ text }: { text: string }) {
  return (
    <ChatBubble type="outgoing" ariaLabel="Your question" avatar={<Avatar ariaLabel="You" iconName="user-profile" />}>
      {text}
    </ChatBubble>
  )
}

interface AnswerBubbleProps {
  text: string
  answer: AnswerInfo | undefined
  streaming: boolean
  askAgainDisabled: boolean
  onAskAgain: () => void
}

/** An Answer with its citations, its status and, if it cites a deleted Document, an alert (ADR-0011). */
function AnswerBubble({ text, answer, streaming, askAgainDisabled, onAskAgain }: AnswerBubbleProps) {
  const citesDeleted = answer?.citations.some((citation) => citation.document_id === null) === true
  return (
    <ChatBubble
      type="incoming"
      ariaLabel="Answer"
      showLoadingBar={streaming}
      avatar={<Avatar color="gen-ai" iconName="gen-ai" ariaLabel="Assistant" loading={streaming} />}
    >
      <SpaceBetween size="s">
        <Box>
          <AnswerText text={text} citations={answer?.citations ?? []} />
        </Box>
        {answer !== undefined && <AnswerSignals answer={answer} />}
        {citesDeleted && (
          <Alert
            type="warning"
            header="This answer cites a deleted document"
            action={
              <Button onClick={onAskAgain} disabled={askAgainDisabled}>
                Ask again with current documents
              </Button>
            }
          >
            The document was deleted after this answer was written: the answer may rely on text that is no longer in
            your documents.
          </Alert>
        )}
      </SpaceBetween>
    </ChatBubble>
  )
}

function WaitingBubble() {
  return (
    <ChatBubble
      type="incoming"
      ariaLabel="Answer"
      showLoadingBar
      avatar={<Avatar color="gen-ai" iconName="gen-ai" ariaLabel="Assistant" loading />}
    >
      <Box color="text-status-inactive">Generating an answer</Box>
    </ChatBubble>
  )
}

interface TranscriptProps {
  messages: BaseMessage[]
  answers: Record<string, AnswerInfo>
  isLoading: boolean
  onAsk: (question: string) => void
}

/** Every message of the Conversation; the last Answer streams while a Question is answered. */
function Transcript({ messages, answers, isLoading, onAsk }: TranscriptProps) {
  const bubbles: ReactNode[] = []
  let question = ''
  let lastType = ''
  messages.forEach((message, index) => {
    const key = String(index)
    lastType = message.type
    if (message.type === 'human') {
      question = message.text
      bubbles.push(<QuestionBubble key={key} text={question} />)
      return
    }
    const asked = question
    bubbles.push(
      <AnswerBubble
        key={key}
        text={message.text}
        answer={answers[String(message.id)]}
        streaming={isLoading && index === messages.length - 1}
        askAgainDisabled={isLoading}
        onAskAgain={() => {
          onAsk(asked)
        }}
      />,
    )
  })
  if (isLoading && lastType !== 'ai') {
    bubbles.push(<WaitingBubble key="waiting" />)
  }
  return <SpaceBetween size="m">{bubbles}</SpaceBetween>
}

function EmptyConversation() {
  return (
    <Box textAlign="center" color="text-body-secondary" padding={{ vertical: 'xxl' }}>
      <Box variant="strong" color="inherit">
        Ask a question about your documents
      </Box>
      <Box variant="p" color="inherit">
        Answers use only your indexed documents, cite the passages they rely on and show how well those support them.
      </Box>
    </Box>
  )
}

interface QuestionInputProps {
  busy: boolean
  onAsk: (question: string) => void
}

function QuestionInput({ busy, onAsk }: QuestionInputProps) {
  const [question, setQuestion] = useState('')
  const tooLong = question.length > MAX_QUESTION_LENGTH
  const canAsk = !busy && !tooLong && question.trim() !== ''
  return (
    <FormField
      stretch
      label="Question"
      errorText={tooLong ? 'A question can be at most 2,000 characters long.' : undefined}
    >
      <PromptInput
        value={question}
        onChange={({ detail }) => {
          setQuestion(detail.value)
        }}
        onAction={() => {
          if (canAsk) {
            onAsk(question.trim())
            setQuestion('')
          }
        }}
        placeholder="Ask a question about your documents"
        actionButtonIconName="send"
        i18nStrings={{ actionButtonAriaLabel: 'Send question' }}
        disableActionButton={!canAsk}
        minRows={1}
        maxRows={8}
      />
    </FormField>
  )
}

/** An old link, or a tab left open, to a Conversation deleted since (ADR-0036). */
function DeletedConversation() {
  const navigate = useNavigate()
  return (
    <Shell>
      <ContentLayout header={<Header variant="h1">Conversation deleted</Header>}>
        <Container>
          <Box textAlign="center" color="text-body-secondary" padding={{ vertical: 'xxl' }}>
            <SpaceBetween size="m">
              <Box variant="p" color="inherit">
                This conversation was deleted. Its questions and answers no longer exist.
              </Box>
              <Button
                onClick={() => {
                  void navigate('/chat')
                }}
              >
                New conversation
              </Button>
            </SpaceBetween>
          </Box>
        </Container>
      </ContentLayout>
    </Shell>
  )
}

function Conversation({ conversationId }: { conversationId: string }) {
  const queryClient = useQueryClient()
  const navigate = useNavigate()
  const notify = useNotify()
  const conversation = useConversation(conversationId)
  const [helpOpen, setHelpOpen] = useState(false)
  const [deleting, setDeleting] = useState<'confirm' | 'busy' | null>(null)
  const transport = useMemo(
    () =>
      new HttpAgentServerAdapter({
        apiUrl: `${window.location.origin}/api`,
        threadId: conversationId,
        // Looked up on every call, so that tests can replace the global fetch.
        fetch: (input, init) => fetch(input, init),
      }),
    [conversationId],
  )
  const stream = useStream<ThreadValues>({
    transport,
    threadId: conversationId,
    // The first Question creates the Conversation: from then on it can be deleted.
    onCreated: () => {
      void queryClient.invalidateQueries({ queryKey: [...CONVERSATIONS_KEY, conversationId], exact: true })
    },
    onCompleted: () => {
      void queryClient.invalidateQueries({ queryKey: CONVERSATIONS_KEY })
    },
  })
  // The live Answer's signals arrive before the stored thread; stored ones win.
  const live = useExtension<AnswerInfo>(stream, ANSWER_EVENT)
  const stored = stream.values.answers ?? {}
  const answers = live === undefined ? stored : { [live.message_id]: live, ...stored }
  const title = conversation.data?.title ?? NEW_CONVERSATION_TITLE

  // A refused or failed Question may come from a Conversation deleted in another tab: look again.
  // A tab that was in the background looks again when it is shown (React Query's default).
  useEffect(() => {
    if (stream.error != null) {
      void queryClient.invalidateQueries({ queryKey: [...CONVERSATIONS_KEY, conversationId] })
    }
  }, [stream.error, queryClient, conversationId])

  const ask = (question: string) => {
    void stream.submit({ messages: [{ type: 'human', content: question }] })
  }

  /** Delete the Conversation, then start a new one; one deleted elsewhere is gone as well. */
  const remove = async () => {
    setDeleting('busy')
    try {
      await deleteConversation(conversationId)
      notify({ type: 'success', header: `${title} deleted` })
    } catch (error) {
      if (!isDeletedConversation(error)) {
        setDeleting(null)
        notify({ type: 'error', header: 'The conversation was not deleted', content: errorMessage(error) })
        return
      }
      notify({ type: 'info', header: 'This conversation was already deleted' })
    }
    queryClient.removeQueries({ queryKey: [...CONVERSATIONS_KEY, conversationId], exact: true })
    void queryClient.invalidateQueries({ queryKey: CONVERSATIONS_KEY, exact: true })
    void navigate('/chat')
  }

  if (isDeletedConversation(conversation.error)) {
    return <DeletedConversation />
  }

  let body: ReactNode
  if (stream.isThreadLoading) {
    body = (
      <Box textAlign="center">
        <Spinner size="large" />
      </Box>
    )
  } else if (stream.messages.length === 0 && !stream.isLoading) {
    body = <EmptyConversation />
  } else {
    body = <Transcript messages={stream.messages} answers={answers} isLoading={stream.isLoading} onAsk={ask} />
  }

  return (
    <Shell help={<ChatHelp />} helpOpen={helpOpen} onHelpChange={setHelpOpen}>
      <ContentLayout
        header={
          <Header
            variant="h1"
            info={
              <Link
                variant="info"
                onFollow={() => {
                  setHelpOpen(true)
                }}
              >
                Info
              </Link>
            }
            description="Questions search every indexed document. Each answer cites its sources."
            actions={
              <SpaceBetween direction="horizontal" size="xs">
                <Button
                  disabled={!conversation.isSuccess}
                  onClick={() => {
                    setDeleting('confirm')
                  }}
                >
                  Delete
                </Button>
                <Button
                  onClick={() => {
                    void navigate('/chat')
                  }}
                >
                  New conversation
                </Button>
              </SpaceBetween>
            }
          >
            {title}
          </Header>
        }
      >
        <Container footer={<QuestionInput busy={stream.isLoading} onAsk={ask} />}>
          <SpaceBetween size="m">
            {body}
            {stream.error != null && (
              <Alert type="error" header="The question was not answered">
                {streamErrorMessage(stream.error)}
              </Alert>
            )}
          </SpaceBetween>
        </Container>
        {deleting !== null && (
          <DeleteConversationDialog
            title={title}
            answering={stream.isLoading}
            busy={deleting === 'busy'}
            onDelete={() => {
              void remove()
            }}
            onCancel={() => {
              setDeleting(null)
            }}
          />
        )}
      </ContentLayout>
    </Shell>
  )
}
