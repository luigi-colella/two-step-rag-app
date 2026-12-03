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
| `caddy` | Single entrypoint: TLS, serves the built SPA, proxies `/api` to the api. |
| `api` | FastAPI: uploads and validation, documents, conversations, the RAG graph, streaming (Agent Protocol subset), rate limits, `/healthz` and `/readyz`. |
| `worker` | No HTTP server. Consumes every job queue: ingestion and maintenance jobs. |
| `scheduler` | Publishes maintenance jobs on a timetable. No database access. |
| `postgres` | `pgvector/pgvector:pg17`. Documents, chunks and vectors, record manager, pending uploads, conversations, stream replay, `job_runs`. |
| `rabbitmq` | RabbitMQ 4.4 with management UI; queues declared in `infra/rabbitmq/definitions.json`. |
| `migrate` | Runs Alembic migrations, then exits. |

## Queues

All queues are quorum queues with a delivery limit and a dead-letter queue `<queue>.dlq`. Names state the origin of the job ([ADR-0015](adr/0015-messaging-with-rabbitmq-and-aio-pika.md)).

| Queue | Published by | Worker behaviour |
|---|---|---|
| `api.documents.ingest` | api (upload confirmed, Retry, Retry all failed, Replace); worker retries and reconciliation also republish here | Split, embed, index; `indexed` on success. Transient errors: republish with exponential backoff, then `failed`. Permanent errors: `failed`. Row not yet visible: retry after 2, 4, 8 s, then discard. Poison message: dead-lettered. |
| `scheduler.documents.reconcile` | scheduler, every 15 minutes | Republish documents stuck in `pending`/`processing`; mark exhausted or dead-lettered ones `failed`. |
| `scheduler.uploads.purge-expired` | scheduler, every 15 minutes | Delete expired Pending Uploads. |

Idempotency, liveness and job freshness: [ADR-0016](adr/0016-scheduler-and-idempotent-worker-jobs.md).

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

Answer statuses: [ADR-0008](adr/0008-deterministic-answer-reliability-signals.md). Streaming: [ADR-0017](adr/0017-streaming-with-langchain-event-streaming.md).
