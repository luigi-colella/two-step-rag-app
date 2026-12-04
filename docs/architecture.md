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
| `worker` | No HTTP server. Consumes every job queue: ingestion and maintenance jobs. Liveness through a heartbeat file. |
| `scheduler` | Publishes maintenance jobs on a timetable. No database access. Liveness through a heartbeat file. |
| `postgres` | `pgvector/pgvector:pg17`. Documents, chunks and vectors, record manager, pending uploads, conversations, stream replay, `job_runs`. |
| `rabbitmq` | RabbitMQ 4.4 with management UI; topology declared in `infra/rabbitmq/definitions.json` and imported at boot. |
| `migrate` | Runs Alembic migrations (`python -m two_step_rag_app.db.migrate`), then exits. `api` and `worker` start after it succeeds. |

`api`, `worker`, `scheduler` and `migrate` run one image built from `backend/Dockerfile`, with different commands. Each reads only the settings it needs (`two_step_rag_app.settings`).

### Health

| Service | Docker healthcheck |
|---|---|
| `caddy` | `GET :2020/healthz`, an internal listener |
| `api` | `GET /healthz`: the process answers. `/readyz` also checks the dependencies and answers 503 `degraded` when one is unusable. |
| `worker`, `scheduler` | `python -m two_step_rag_app.<service>.healthcheck`: the heartbeat file is at most 60 s old |
| `postgres` | `pg_isready` |
| `rabbitmq` | `rabbitmq-diagnostics check_running` and `check_port_connectivity` |

## Queues

All queues are quorum queues with a delivery limit and a dead-letter queue `<queue>.dlq`. Names state the origin of the job ([ADR-0015](adr/0015-messaging-with-rabbitmq-and-aio-pika.md)). Jobs are published to the default exchange with the queue name as routing key; the `job-queues` policy dead-letters (at least once, delivery limit 5) to the `dead-letter` exchange, which routes each message to the DLQ of its queue. The scheduler queues have a single active consumer.

| Queue | Published by | Worker behaviour |
|---|---|---|
| `api.documents.ingest` | api (upload confirmed, Retry, Retry all failed, Replace); worker retries and reconciliation also republish here | Split, embed, index; `indexed` on success. Transient errors: republish with exponential backoff, then `failed`. Permanent errors: `failed`. Row not yet visible: retry after 2, 4, 8 s, then discard. Poison message: dead-lettered. |
| `scheduler.documents.reconcile` | scheduler, every 15 minutes | Republish documents stuck in `pending`/`processing`; mark exhausted or dead-lettered ones `failed`. |
| `scheduler.uploads.purge-expired` | scheduler, every 15 minutes | Delete expired Pending Uploads. |

Idempotency, liveness and job freshness: [ADR-0016](adr/0016-scheduler-and-idempotent-worker-jobs.md).

## Documents api

Routes under `/api`, described in the OpenAPI document at `/api/openapi.json`. Refusals answer a JSON body with a `code` and a `message` written for the user.

| Route | Purpose |
|---|---|
| `GET /documents` | Every Document with its status, newest first; `retryable` marks failed and stuck ones. |
| `POST /documents` | Upload a file: 201 with the Document, or 202 with a Pending Upload when it has `<script>` elements. A file named like an existing Document is refused (`name_conflict`) unless `keep_both` is set. |
| `GET /documents/{id}` | A Document with its text, front matter and the number of Answers citing it. |
| `DELETE /documents/{id}` | Delete the Document, its Chunks and record-manager entries, and clear the excerpts of the Citations to it, in one transaction. |
| `POST /documents/{id}/replace` | Delete the Document and upload a file in its place, in one transaction. |
| `POST /documents/{id}/retry`, `POST /documents/retry-failed` | Queue failed (or stuck) Documents again. |
| `POST /pending-uploads/{id}/confirm`, `DELETE /pending-uploads/{id}` | Store the Pending Upload without its scripts, or discard it. |

Every request counts against per-IP rate limits ([ADR-0028](adr/0028-per-ip-rate-limits-in-the-api.md)). Each response carries an `X-Request-ID` header, also written in the api's JSON logs.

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
