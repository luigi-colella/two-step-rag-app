---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Document lifecycle

## Context and Problem Statement

Users upload, update and remove documents while conversations keep citing them. What operations exist, how are documents updated, and what happens to answers that cite a deleted document?

## Decision Drivers

* A small, explainable set of operations.
* Deleted content must stop being retrievable and must not survive in stored citation excerpts.
* Conversation history stays readable.
* The UI explains consequences before they happen.

## Considered Options

* Upload, list, delete and guided replace, without versions
* Document versioning (a new upload with the same name creates a new version)

## Decision Outcome

Chosen option: "Upload, list, delete and guided replace, without versions", because it covers updating a document without the complexity of version history.

* **Upload** creates a document with status `pending`; the worker moves it to `processing`, then `indexed` or `failed` with a reason ([ADR-0015](0015-messaging-with-rabbitmq-and-aio-pika.md)).
* **List** shows every document with its status and failure reason; failed or stuck documents offer **Retry**, and the list offers **Retry all failed**.
* **Replace** is a guided action on a document: a dialog explains that the current document is deleted, the new file indexed, and past answers will show it as deleted; then it performs delete + upload.
* Uploading a file whose name matches an existing document shows: "A document named X already exists. Replace it?" with **Replace** and **Keep both**.
* **Delete** asks for confirmation and states how many answers cite the document. In **one database transaction** it removes the document text, its chunks and vectors, its record-manager entries and the cited excerpts stored with past answers.
* Past answer text stays. Citations to a deleted document show a "Deleted document" label whose popover gives the deletion date. A conversation with deleted sources shows an alert with **Ask again with current documents**.
* The Documents page has a Cloudscape help panel explaining that there are no versions and how to update a document.

### Consequences

* Good, because deleted content can no longer be retrieved or quoted from stored excerpts.
* Bad, because past answer text may still paraphrase deleted content; the deleted-source label makes this visible.
* Bad, because there is no history of earlier versions of a document.

### Confirmation

Failure-mode tests: delete during a streaming answer, deleted document cited in history, single-transaction rollback when any delete step fails.

## Pros and Cons of the Options

### Document versioning

* Good, because earlier versions stay available.
* Bad, because retrieval, citations and the UI must all handle versions.
