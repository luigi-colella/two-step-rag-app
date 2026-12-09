---
status: accepted
date: 2026-12-09
decision-makers: project maintainer
---

# Conversation deletion

## Context and Problem Statement

Conversations only accumulate: nothing removes one, and the conversation list in the side navigation keeps every Conversation ever answered. Users need to delete a Conversation. A Conversation's id is chosen by the browser, and a thread that does not exist yet is a new Conversation: opening `/chat/<id>` for an unknown id shows an empty Conversation, and its first Question creates it with that id ([ADR-0017](0017-streaming-with-langchain-event-streaming.md)). A Question may be streaming when the user deletes, and another tab may follow the thread. What does deleting remove, what happens to a running answer, and what do open streams and old links see?

## Decision Drivers

* Deleted questions and answers must not remain stored.
* An old link or another open tab must tell a deleted Conversation apart from a new one, and must not bring it back with a new Question.
* Deleting is always possible, without waiting for an answer to finish.
* No client waits forever on a thread that no longer exists.

## Considered Options

* Hard delete with a tombstone: remove the content, keep the id marked as deleted
* Hard delete of everything, the Conversation's row included
* Soft delete: mark the Conversation as deleted and keep its content

## Decision Outcome

Chosen option: "Hard delete with a tombstone", because it removes every question and answer while keeping just enough to recognise the id as deleted.

* `DELETE /conversations/{id}` removes, in **one database transaction**, the Conversation's messages, their Citations, its runs and their stored events. The `conversations` row stays as a tombstone: `deleted_at` is set and the title is cleared. An unknown id is a 404 `conversation_not_found`; a deleted one is a 404 `conversation_deleted`.
* A **running answer is cancelled**, not waited for: the run's task in the api process stops (and with it the model call), its run fails with "This conversation was deleted.", then the deletion proceeds. Runs live in the single api process ([ADR-0017](0017-streaming-with-langchain-event-streaming.md)), so the api can always find and stop them.
* **Open event streams** of the thread are closed by the server. The client's reconnection gets a 404 `conversation_deleted` and stops retrying.
* Every route of a deleted thread answers 404 `conversation_deleted`, and `run.start` on it is refused, so a stale tab cannot recreate it. `GET /conversations/{id}` lets the chat page show "This conversation was deleted" for old links.
* The chat page offers **Delete** with a confirmation dialog; after deletion it opens a new Conversation and drops the entry from the list.

### Consequences

* Good, because no question, answer or excerpt of a deleted Conversation stays in the database.
* Good, because deleted Conversations stay recognisable: old links and other tabs show the deletion instead of an empty Conversation.
* Bad, because one row per deleted Conversation (its id and dates) is kept forever.
* Bad, because traces already sent to LangSmith ([ADR-0019](0019-observability-with-langsmith.md)) are not deleted; they expire with LangSmith's retention.

### Confirmation

Failure-mode tests: deleting while an answer streams, deleting an already deleted Conversation, a Question asked in a deleted Conversation, and an open stream of a deleted thread. A Playwright scenario deletes a Conversation.

## Pros and Cons of the Options

### Hard delete of everything

* Good, because nothing at all is kept.
* Bad, because a deleted id looks like a new Conversation: an old link shows an empty Conversation, and a Question from a stale tab recreates it under the same id.

### Soft delete

* Good, because a deleted Conversation could be restored.
* Bad, because deleted questions and answers stay stored, which is not what a user who deletes them expects.
