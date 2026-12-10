# Architecture

Decisions behind this design are in [`docs/adr/`](adr/README.md).

## Services

```mermaid
flowchart LR
  user([Browser]) -->|HTTPS| caddy[caddy<br/>TLS + static SPA]
  caddy -->|/api| api[api<br/>FastAPI + LangGraph]
  api -->|SSE| caddy
  api --> pg[(postgres<br/>pgvector + full-text)]
  api -->|api.documents.ingest| mq{{rabbitmq}}
  scheduler[scheduler<br/>APScheduler] -->|scheduler.documents.reconcile<br/>scheduler.uploads.purge-expired| mq
  mq --> worker[worker<br/>ingestion + maintenance]
  worker --> pg
  worker -->|retry| mq
  api --> gemini[[Gemini API]]
  worker --> gemini
  api -.->|optional traces| langsmith[[LangSmith]]
  migrate[migrate<br/>Alembic, one-shot] --> pg
```

| Service | Role |
|---|---|
| `caddy` | Single entrypoint: TLS, serves the built SPA, proxies `/api/*` to the api. Image built from `frontend/Dockerfile`; configuration in `infra/caddy/Caddyfile`. |
| `api` | FastAPI: uploads and validation, documents, conversations, the RAG graph, streaming (Agent Protocol subset), rate limits. Application routes live under `/api`; `/healthz` and `/readyz` are at the root and are not proxied by Caddy. |
| `worker` | No HTTP server. Consumes the job queues: ingestion and the scheduled maintenance Jobs. Liveness through a heartbeat file. |
| `scheduler` | Publishes the maintenance Jobs on a timetable (APScheduler). No database access. Liveness through a heartbeat file. |
| `postgres` | `pgvector/pgvector:pg17`. Documents, chunks and vectors, record manager, pending uploads, conversations, streamed answer runs and their replay buffers, `job_runs`. |
| `rabbitmq` | RabbitMQ 4.4 with management UI; topology declared in `infra/rabbitmq/definitions.json` and imported at boot. |
| `migrate` | Runs Alembic migrations (`python -m base_langchain_rag.db.migrate`), then exits. `api` and `worker` start after it succeeds. |

`api`, `worker`, `scheduler` and `migrate` run one image built from `backend/Dockerfile`, with different commands. Each reads only the settings it needs (`base_langchain_rag.settings`).

### Health

| Service | Docker healthcheck |
|---|---|
| `caddy` | `GET :2020/healthz`, an internal listener |
| `api` | `GET /healthz`: the process answers. `/readyz` checks the database, the broker, that every queue has a consumer (the worker is up) and that every scheduled Job ran in the last two intervals (the scheduler is up), and answers 503 `degraded` naming the failed checks. |
| `worker`, `scheduler` | `python -m base_langchain_rag.<service>.healthcheck`: the heartbeat file is at most 60 s old (both beat only while connected to the broker) |
| `postgres` | `pg_isready` |
| `rabbitmq` | `rabbitmq-diagnostics check_running` and `check_port_connectivity` |

## Queues

All queues are quorum queues with a delivery limit and a dead-letter queue `<queue>.dlq`. Names state the origin of the job ([ADR-0015](adr/0015-messaging-with-rabbitmq-and-aio-pika.md)). Jobs are published to the default exchange with the queue name as routing key; the `job-queues` policy dead-letters (at least once, delivery limit 5) to the `dead-letter` exchange, which routes each message to the DLQ of its queue. The scheduler queues have a single active consumer. The `scheduler-dead-letter-queues` policy expires dead letters of the scheduler queues after 7 days: a scheduled Job that expires unread is dead-lettered too, and nothing reads those queues.

| Queue | Published by | Worker behaviour |
|---|---|---|
| `api.documents.ingest` | api (upload confirmed, Retry, Retry all failed, Replace); worker retries and reconciliation also republish here | Split, embed, index; `indexed` on success. Transient errors: republish with exponential backoff, then `failed`. Permanent errors: `failed`. Row not yet visible: retry after 2, 4, 8 s, then discard. Poison message: dead-lettered. |
| `scheduler.documents.reconcile` | scheduler, every 15 minutes | Take the dead letters of `api.documents.ingest` and fail their Documents; fail stuck Documents out of attempts; republish the other stuck Documents. |
| `scheduler.uploads.purge-expired` | scheduler, every 15 minutes | Delete expired Pending Uploads. |

Idempotency, liveness and job freshness: [ADR-0016](adr/0016-scheduler-and-idempotent-worker-jobs.md); details under [Maintenance](#maintenance).

### Messages

Publishers use publisher confirms and `mandatory=True`: a message that the broker refuses or cannot route raises an error instead of being lost. An `api.documents.ingest` body is JSON: `{"document_id": "<uuid>", "attempt": 1, "lookups": 0}`. `attempt` counts tries after transient failures and `lookups` counts searches for a Document that was not visible yet; both start at the values shown. A delayed job carries the header `x-opt-delivery-time` (epoch milliseconds, a 64-bit integer), which RabbitMQ 4.4 quorum queues honour natively. A scheduled Job's body is JSON: `{"idempotency_key": "<queue>:<slot start, ISO 8601>", "scheduled_at": "<slot start>"}`, and its message expires (`expiration`) after one interval. Consumers declare their queue passively, so a missing queue stops the service at start; a message is acked only after its handler's database work has committed.

## Ingestion

The worker (`base_langchain_rag.worker`) handles an ingest job in three steps:

1. **Start.** One transaction moves the Document from `pending` (or `processing`, after a crash) to `processing` and counts the attempt in `ingest_attempts`. A Document that is `indexed` or `failed` is skipped; a Document that does not exist yet is looked for again after 2, 4 and 8 seconds, then the job is discarded.
2. **Index.** The text is split into Chunks by LangChain's `MarkdownHeaderTextSplitter` and `RecursiveCharacterTextSplitter` (1,500 characters, no overlap; [ADR-0029](adr/0029-langchain-markdown-splitting-and-unsupported-markdown.md)), embedded with `gemini-embedding-001` in 768 dimensions ([ADR-0006](adr/0006-gemini-models-through-langchain.md)) and written to `chunks` by `PGVectorStore` (with `content_tsv` for full-text search) through LangChain's indexing API and `SQLRecordManager` ([ADR-0009](adr/0009-pgvectorstore-hybrid-search-and-indexing.md)). A Chunk's id is derived from the SHA-256 of its text and metadata, and the record manager's group is the Document id, so indexing again writes nothing new. Chunk metadata: `document_id` (a column) and `heading_path`. Text with Markdown the splitter does not handle, or whose split would lose or change text, is refused before anything is embedded (FM-45).
3. **Finish.** The Document becomes `indexed`, unless it was deleted or reset by Retry meanwhile.

Text that cannot be split (ADR-0029) or a rejection of the content by Gemini (an HTTP client error other than 408 or 429) fails the Document at once. Any other error is transient: the job is published again with the next attempt number after an exponential backoff with jitter (10 s base, 10 min cap), and the Document fails after `INGEST_MAX_ATTEMPTS` attempts. The worker touches its heartbeat file only while its connection to the broker is up.

## Maintenance

The scheduler (`base_langchain_rag.scheduler`) runs one APScheduler timetable per scheduler queue, every `RECONCILE_INTERVAL_SECONDS` and `PURGE_EXPIRED_INTERVAL_SECONDS` (15 minutes by default). Slots are aligned on whole multiples of the interval since the Unix epoch, so any scheduler instance gives a slot the same idempotency key; each Job is also published at start for the current slot. A Job the broker does not confirm is logged and published again at the next slot (FM-51).

The worker consumes the scheduler queues with prefetch 1 and handles a Job in one transaction:

1. **Stale check.** A Job whose `scheduled_at` is more than one interval old is skipped (FM-23).
2. **Claim.** The idempotency key is inserted into `job_runs`; if it is already there the Job has run and is skipped (FM-22).
3. **Work.**
   - *Reconcile.* Up to 100 dead letters of `api.documents.ingest` are taken from its DLQ: each one fails its Document if the Document is still `pending` or `processing` and has not changed status since the job died (RabbitMQ records the time in the `x-death` header, to the second). Then the Documents stuck in `pending` or `processing` for longer than `DOCUMENTS_STUCK_AFTER_SECONDS` fail if they used `INGEST_MAX_ATTEMPTS` attempts, and are otherwise republished to `api.documents.ingest` with their next attempt number and their stuck timer restarted (FM-21).
   - *Purge expired.* Pending Uploads whose `expires_at` has passed are deleted.
4. **Commit, then settle.** The dead letters are acked after the commit and the message after that. Any failure rolls the whole Job back, puts the dead letters back in the DLQ and requeues the message (FM-52).

## Documents api

Routes under `/api`, described in the OpenAPI document at `/api/openapi.json`. Refusals answer a JSON body with a `code` and a `message` written for the user.

| Route | Purpose |
|---|---|
| `GET /documents` | Every Document with its status, newest first; `retryable` marks failed and stuck ones. |
| `POST /documents` | Upload a file: 201 with the Document, or 202 with a Pending Upload when it has `<script>` elements. A file with Markdown that is not supported yet is refused (`unsupported_markdown`, 422). A file named like an existing Document is refused (`name_conflict`) unless `keep_both` is set. |
| `GET /documents/{id}` | A Document with its text, front matter and the number of Answers citing it. |
| `DELETE /documents/{id}` | Delete the Document, its Chunks and record-manager entries, and clear the excerpts of the Citations to it, in one transaction. |
| `POST /documents/{id}/replace` | Delete the Document and upload a file in its place, in one transaction. |
| `POST /documents/{id}/retry`, `POST /documents/retry-failed` | Queue failed (or stuck) Documents again. |
| `POST /pending-uploads/{id}/confirm`, `DELETE /pending-uploads/{id}` | Store the Pending Upload without its scripts, or discard it. |
| `GET /documents/{id}/passages/{chunk_id}` | Where a Chunk (a cited passage) lies in the Document's text: `start` and `end` in code points, and its heading path. The Chunk is found by its characters that are not whitespace (FM-46); `passage_not_found` (404) when it is not the Document's or its text is not there (FM-58). |
| `GET /conversations` | The 50 most recently active Conversations that have a stored message, with their titles. |
| `GET /conversations/{id}` | A Conversation's title and dates; `conversation_not_found` (404) before its first Question, `conversation_deleted` (404) once deleted. |
| `DELETE /conversations/{id}` | Delete a Conversation ([ADR-0036](adr/0036-conversation-deletion.md)): stop its running answer, then remove its messages, Citations, runs and stored events in one transaction, keeping only its id as a tombstone. 404 `conversation_not_found` or `conversation_deleted` (FM-62). |

Every request counts against per-IP rate limits ([ADR-0028](adr/0028-per-ip-rate-limits-in-the-api.md)). Each response carries an `X-Request-ID` header, also written in the api's JSON logs.

## Frontend

A single-page React application (`frontend/`) built from Cloudscape components ([ADR-0018](adr/0018-cloudscape-design-system.md)) and served by Caddy, which answers every path that is not a file with `index.html`.

| Path | Page |
|---|---|
| `/` | Redirects to `/chat`. |
| `/chat` | Starts a Conversation: redirects to `/chat/<new UUID>`; the first Question creates it. |
| `/chat/:conversationId` | A Conversation: its Questions and Answers streamed with `useStream` and `HttpAgentServerAdapter` ([ADR-0017](adr/0017-streaming-with-langchain-event-streaming.md)), each Answer with its citation popovers, Answer Status, model name and, when it cites a deleted Document, an alert with **Ask again with current documents** (FM-29); **Delete** with a confirmation dialog, after which a new Conversation opens; a help panel. A deleted Conversation, opened from an old link or shown again in another tab, says "Conversation deleted" (FM-63, FM-64). |
| `/documents` | The Library: upload, statuses, Retry, Retry all failed, Replace and Delete, with a help panel. Titles open the document view. |
| `/documents/:documentId` | A Document: details, front matter and its text as written (Markdown and HTML shown as text, never rendered); `?passage=<chunk id>` highlights a cited passage and scrolls to it. |

* **API client.** `src/api/schema.ts` holds the types of the api's routes, generated from `frontend/openapi.json`, which the backend writes (`npm --prefix frontend run generate:api`, [ADR-0031](adr/0031-api-client-types-generated-with-openapi-typescript.md)). Requests go through `openapi-fetch`; any refusal becomes an `ApiError` carrying the api's `code` and user-facing `message` (FM-57 for answers that are not refusals).
* **Server state.** TanStack Query caches the list of Documents and reads it again every 2 seconds while a Document is `pending` or `processing`, and after every change.
* **Routing.** React Router; the side navigation follows links without reloading the page and lists the recent Conversations. The chat page, with LangChain's streaming client, is a separate bundle loaded when a Conversation opens.
* **Uploads.** A refused upload opens the dialog its `code` asks for: a Pending Upload (202) the scripts dialog, `name_conflict` the Replace / Keep both dialog, `duplicate` the duplicate dialog; any other refusal is a notification with the api's message.
* **Tests.** Vitest with Testing Library and Cloudscape's test utilities, against an in-memory fake of the api's routes (`tests/fakeApi.ts`), 100% coverage. The chat page runs LangChain's real `useStream` against an in-memory fake of the thread routes (`tests/fakeThreads.ts`). Playwright end-to-end tests (`e2e/`) run in Chromium against the compose stack, locally and in CI, with deterministic fake models (`FAKE_AI_MODELS=true`, [ADR-0032](adr/0032-fake-ai-models-for-end-to-end-tests.md)).

## Upload flow

```mermaid
sequenceDiagram
  participant U as User
  participant A as api
  participant DB as postgres
  participant Q as rabbitmq
  participant W as worker
  U->>A: upload file.md
  A->>A: validate, parse, find script elements
  A->>A: split the text without scripts
  alt unsupported Markdown
    A-->>U: rejected, naming elements and lines
  end
  alt scripts found
    A->>DB: store Pending Upload (expires in 1h)
    A-->>U: confirm removal?
    U->>A: continue
  end
  A->>A: sanitize, fingerprint
  A->>DB: BEGIN, insert Document (pending)
  A->>Q: publish api.documents.ingest (confirm)
  A->>DB: COMMIT
  A-->>U: Document pending
  Q->>W: ingest job
  W->>DB: split, embed, index, status indexed
  W->>Q: ack
```

The api checks an upload in this order, so a file gets the first refusal that applies: validation, script detection and removal, the Fingerprint of the sanitized text (front matter included), Duplicate (refused before asking about scripts), same-name conflict, then the Pending Upload or the insert. The insert is `INSERT … ON CONFLICT (fingerprint) DO NOTHING`: a concurrent identical upload waits on the unique index, inserts nothing and is refused as a Duplicate (FM-07).

## Question flow

```mermaid
flowchart LR
  q[Question] --> rewrite{follow-up?}
  rewrite -->|yes| rw[rewrite<br/>standalone query]
  rewrite -->|no| ret
  rw --> ret[retrieve<br/>hybrid search + cutoff]
  ret -->|nothing above cutoff| nf[Not found]
  ret --> gen[generate<br/>answer with n citations]
  gen --> val[validate citations]
  val --> st[Supported / Unsupported / Not found]
```

The graph (`base_langchain_rag.rag`, [ADR-0007](adr/0007-two-step-rag-with-langgraph.md)) is a LangGraph `StateGraph` with at most two LLM calls per Question:

1. **rewrite** runs only when the Conversation has earlier turns. It sends the last three turns and the Question to the chat model and gets back a standalone query. It is tagged `nostream`, so its tokens never reach the user.
2. **retrieve** runs hybrid search with the retrieval cutoff ([ADR-0030](adr/0030-retrieval-cutoff-on-similarity-or-keyword-match.md)): 20 candidates from the vector search and 20 from full-text search; a vector result passes if its cosine similarity is at least `RETRIEVAL_MIN_SIMILARITY` (0.60), every full-text result passes; reciprocal rank fusion orders them and at most `RETRIEVAL_TOP_K` (6) Chunks of `indexed` Documents are kept. If none is left, **abstain** answers "Not found in your documents." without calling the model.
3. **generate** sends the Chunks to the chat model as numbered, escaped `<source>` elements inside the user message; the system message declares them data, never instructions. The model cites them with `[n]` markers, or replies exactly "Not found in your documents." when they lack the answer.
4. The Answer Status follows from the markers ([ADR-0008](adr/0008-deterministic-answer-reliability-signals.md)): the abstention message is **Not found**; at least one marker and every marker numbering a source is **Supported**; anything else is **Unsupported**. Markers may be single (`[1]`), adjacent (`[1][3]`) or grouped (`[1, 3]`).

Both `generate` and `abstain` end with an `answer` event on LangGraph's custom stream channel: the status, the model name and every Citation (marker, Chunk and Document ids, title, heading path, excerpt). Streaming: [ADR-0017](adr/0017-streaming-with-langchain-event-streaming.md).

The chat model is `CHAT_MODEL` (default `google_genai:gemini-3.5-flash-lite`), built with LangChain's `init_chat_model` when the api starts, so an unknown provider or a missing integration package stops the api at once. Queries are embedded with the same Gemini embeddings as the Chunks.

**Conversations.** A Question and its Answer are stored together once the graph has answered, in one transaction, with the Answer's Citations (`conversations`, `messages`, `citations`; no LangGraph checkpointer). A Conversation is created when its first Question starts, titled with that Question's first line. The cited Documents are locked against deletion until the commit (`FOR KEY SHARE`); a Citation of a Document deleted meanwhile is stored as a deleted-document Citation (FM-28). A Question the graph could not answer is not stored: an exhausted AI quota is reported as "The AI service quota is exhausted, try again later" (FM-32). Questions are at most 2,000 characters (FM-53). Deleting a Conversation keeps its row as a tombstone, with `deleted_at` set and the title cleared ([ADR-0036](adr/0036-conversation-deletion.md)); storing an Answer locks the Conversation (`FOR KEY SHARE`), so none is stored in a Conversation deleted meanwhile. Runs are traced to LangSmith only when `LANGSMITH_TRACING` is `true` ([ADR-0019](adr/0019-observability-with-langsmith.md)).

## Streaming

Answers stream to the browser over the subset of the Agent Protocol that LangChain's `HttpAgentServerAdapter` uses ([ADR-0017](adr/0017-streaming-with-langchain-event-streaming.md)); the code is in `base_langchain_rag.streaming`. A thread is a Conversation with the same id, chosen by the client; the first Question creates it.

| Route (under `/api`) | Purpose |
|---|---|
| `POST /threads/{id}/commands` | `run.start` with a human message in `input.messages` asks a Question and answers `{"type": "success", "result": {"run_id": ...}}`. Refusals are protocol errors with a message for the user: `invalid_argument` (empty, too long or no human message, FM-53; a deleted Conversation, FM-63), `not_supported` (another Question of the Conversation is being answered, FM-55), `unknown_command` (any other command). |
| `POST /threads/{id}/stream/events` | Server-sent events (`event: message`, `id:` the event id) of the thread after `since`, then live ones; filtered by `channels`, `namespaces` and `depth`. A keep-alive comment is sent every 15 seconds of silence. The stream ends only when the Conversation is deleted (FM-64); a deleted thread's stream is a 404 `conversation_deleted`, which ends the client's reconnections. A thread that does not exist yet streams the events of its first run: the client subscribes to a new Conversation before asking (LangChain's adapter reads a missing thread's state as empty, not as missing: `HttpAgentServerAdapter.getState` returns `null` on a 404, so the SDK's own deferral for missing threads never starts). |
| `GET /threads/{id}/state`, `POST /threads/{id}/history` | The thread state: `values.messages` (LangChain message dictionaries, with the stored ids), `values.answers` (status, model name and Citations of each Answer, by message id) and `next`, which is non-empty while a Question is being answered. History holds only the current state. 404 `conversation_deleted` for a deleted Conversation. |

A **run** answers one Question:

1. `run.start` stores the run (`stream_runs`) and its first events in one transaction, then answers in a task of the api process.
2. The graph runs with `astream_events(version="v3")`. Only the Answer's tokens leave the server, as `messages` events whose message id is the id the Answer will be stored with; the graph's state (retrieved Chunks, history) does not. An Abstention that no model wrote is streamed as a whole message.
3. The graph's final event goes out on the custom channel `answer` (`custom:answer`): status, model name and Citations, with the message id.
4. The Question and Answer are stored; a `values` event carries the stored thread (a Citation of a Document deleted meanwhile has no Document fields), then `lifecycle` `completed`.

Any failure ends the run with `lifecycle` `failed` and an `error` for the user, and stores no message: quota exhausted (FM-32), no answer after 180 seconds (FM-54), the api stopping (FM-56), or any other error ("The question could not be answered. Please try again.").

Every event is stored in `stream_events` before subscriptions are woken, and a subscription reads the stored events after its cursor, so a client that reconnects with the last sequence number it saw misses nothing and gets nothing twice (FM-33). Sequence numbers grow across the runs of a Conversation; only the latest run and its events are kept. Event ids are `<run id>:<seq>`, and `synth:<run id>:<seq>` for the `lifecycle` events the server writes. The thread state's `created_at` is when its values were taken: the client skips replayed events older than that.

Runs live in the api process, which therefore runs as a single process (like the rate limits, [ADR-0028](adr/0028-per-ip-rate-limits-in-the-api.md)). At shutdown the running answers fail with "The service restarted before the answer was complete. Please ask again." and event streams are closed after 5 seconds; at start, the runs a crash left running fail the same way. A run that is marked running but no longer exists in the process never blocks its Conversation. Deleting a Conversation locks it, cancels its running answer, which fails with "This conversation was deleted." (FM-61), deletes it and ends its subscriptions.

## Evaluations

Evaluations are not a service and the repository holds no evaluation suite ([ADR-0035](adr/0035-evaluations-in-langsmith-on-traced-runs.md)). With tracing on, every graph run carries the metadata `thread_id` (the Conversation's id), `question_id` and `answer_id`, and answer quality is evaluated in LangSmith on those traces. Details: [`docs/evals.md`](evals.md).
