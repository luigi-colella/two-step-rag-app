# Glossary

The domain language of base-langchain-rag. Code identifiers, UI labels and documentation use these terms.

**Library**
The single collection of all Documents. Every Question searches the whole Library.

**Document**
A Markdown file accepted into the Library, stored as sanitized text. Identified by its id; shown by its display title (front matter `title`, else the file name).
_Avoid_: file (after acceptance), source

**Document Status**
Where a Document is in its life: `pending` (waiting for ingestion), `processing`, `indexed` (searchable), `failed` (with a reason the user can read).

**Pending Upload**
An uploaded file that contains `<script>` elements and waits for the user to confirm their removal. Expires after one hour. Not a Document yet.

**Unsupported Markdown**
Markdown that the splitter cannot process correctly yet, such as code blocks and tables (ADR-0029). An upload that contains any is rejected, naming each element and its lines.

**Fingerprint**
The SHA-256 of a Document's normalized text. Two Documents with the same Fingerprint are Duplicates.

**Duplicate**
An upload whose Fingerprint matches an existing Document. Rejected.

**Chunk**
A passage of a Document produced by heading-aware splitting, carrying its heading path. The unit of retrieval and citation.
_Avoid_: segment, node, split

**Conversation**
A sequence of Questions and Answers. Follow-up Questions are interpreted in its context. Deleting it removes its Questions, Answers and Citations; only its id stays, marked as deleted, so that old links say "Conversation deleted" (ADR-0036).
_Avoid_: thread (that is the streaming transport's term), chat session

**Question**
A natural-language request from the user within a Conversation.
_Avoid_: query (reserved for the rewritten search text)

**Answer**
The generated reply to a Question, with Citations and an Answer Status.

**Citation**
A `[n]` marker in an Answer pointing to a Chunk retrieved for that Question. A Citation whose Document was deleted is shown as a "Deleted document".

**Answer Status**
The reliability signal of an Answer: **Supported** (every Citation valid, at least one), **Unsupported** (no valid Citation), **Not found** (Abstention).

**Retrieval Cutoff**
The test a retrieved Chunk must pass to reach the model: cosine similarity to the query at or above `RETRIEVAL_MIN_SIMILARITY`, or a full-text match of every word of the query (ADR-0030).

**Abstention**
The system declining to answer because no retrieved Chunk passes the retrieval cutoff, or the documents do not contain the answer. Shown as "Not found in your documents".

**Job**
A unit of background work sent through RabbitMQ to the worker, either by the api (ingest) or by the scheduler (maintenance). Executed at most once in effect, thanks to its idempotency key.

**Scheduled Job**
A maintenance Job that the scheduler publishes once per slot of its interval. Its idempotency key is `<queue>:<slot>`, recorded in `job_runs` when it runs.

**Reconciliation**
The scheduled Job that repairs Documents left in ingestion: it fails those whose ingest job was dead-lettered or that used every attempt, and queues the other stuck ones again.
