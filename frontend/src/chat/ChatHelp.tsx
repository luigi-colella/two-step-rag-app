import HelpPanel from '@cloudscape-design/components/help-panel'

/** How Questions are answered, how far to trust an Answer, and deletion (ADR-0008, ADR-0011, ADR-0036). */
export function ChatHelp() {
  return (
    <HelpPanel header={<h2>Chat</h2>}>
      <p>
        Each question searches every indexed document in the Library. The answer is written only from the passages
        found, and cites them with numbers such as [1]: select a number to read the passage and open it in its
        document.
      </p>
      <p>Follow-up questions are read in the context of the conversation.</p>
      <h3>Answer statuses</h3>
      <dl>
        <dt>Supported</dt>
        <dd>The answer cites at least one passage, and every citation points to a passage found for the question.</dd>
        <dt>Unsupported</dt>
        <dd>The answer has no valid citation. Check it against your documents before relying on it.</dd>
        <dt>Not found</dt>
        <dd>No passage matched the question, or the passages found do not contain the answer.</dd>
      </dl>
      <p>
        A citation proves where a statement comes from, not that the passage says it: read the cited passages. Each
        answer names the model that wrote it.
      </p>
      <h3>Deleted documents</h3>
      <p>
        When a cited document is deleted, its citations show &quot;Deleted document&quot; and the answer offers to ask
        the question again with the current documents.
      </p>
      <h3>Deleting a conversation</h3>
      <p>
        Delete removes the conversation&apos;s questions and answers; this cannot be undone. An answer being written is
        stopped. Links to a deleted conversation show that it was deleted.
      </p>
    </HelpPanel>
  )
}
