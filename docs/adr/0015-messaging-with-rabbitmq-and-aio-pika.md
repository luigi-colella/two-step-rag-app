---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Messaging with RabbitMQ and aio-pika

## Context and Problem Statement

Ingestion (splitting, embedding through a rate-limited API, indexing) must run outside the request. The api and the scheduler hand work to the worker. Which broker and client do we use, how are messages routed, and how do we keep database state and messages consistent?

## Decision Drivers

* A dedicated broker for jobs and backend service-to-service communication.
* Asyncio end to end (FastAPI, LangGraph, worker).
* Retries with delay on rate limits, dead-lettering of poison messages.
* A message sent to a queue that does not exist must fail loudly.
* No document may stay without a job, and no job may refer to a document that was never committed.
* Every branch testable.

## Considered Options

Broker:

* RabbitMQ 4.4
* A Postgres-based queue (for example `taskiq-postgres`, `SKIP LOCKED`)

Client:

* aio-pika
* Pika (used in the official RabbitMQ tutorials)
* FastStream
* Taskiq with aio-pika
* Celery
* Dramatiq

Routing:

* One queue per job type, named by origin
* A topic exchange with wildcard bindings

Consistency:

* Publish before commit, with publisher confirms
* Transactional outbox

## Decision Outcome

Chosen options: "RabbitMQ 4.4", "aio-pika", "one queue per job type, named by origin", "publish before commit, with publisher confirms".

* **Queues** are quorum queues, each with a dead-letter exchange to `<queue>.dlq` and a delivery limit. Names state the origin of the job:
  * `api.documents.ingest`
  * `scheduler.documents.reconcile`
  * `scheduler.uploads.purge-expired`
* Queues, DLQs and policies are declared in the versioned `infra/rabbitmq/definitions.json`, loaded at broker start; services declare queues passively and fail fast if one is missing.
* Publishers use **publisher confirms** and `mandatory=True`: an unroutable message is returned as an error. Queue names come from a shared Python enum, so a typo is a type error.
* **Publish before commit.** The api inserts the document in an open transaction, publishes to `api.documents.ingest`, waits for the confirm, then commits. If publishing fails, the transaction rolls back and the user gets an error. If the commit fails after publishing, the worker does not find the row and discards the message after short retries. If the message arrives before the commit is visible, the worker retries after 2, 4 and 8 seconds.
* **Retries** on transient errors (HTTP 429, timeouts, unavailable services) republish the message with an attempt counter and `x-opt-delivery-time` (exponential backoff with jitter), then ack the original; past the maximum attempts the document becomes `failed`. Permanent errors mark the document `failed` immediately. Worker retries and reconciliation republish to `api.documents.ingest`: the job's origin stays the api.
* Messages are acked only after the database work commits; redelivery after a crash is safe because indexing is idempotent ([ADR-0009](0009-pgvectorstore-hybrid-search-and-indexing.md)).
* aio-pika uses `connect_robust` for automatic reconnection.

### Consequences

* Good, because each failure has a defined path: retry, fail with a reason, or dead-letter.
* Good, because a wrong queue name cannot be published silently.
* Bad, because the broker is one more service to operate.
* Bad, because with at-least-once delivery every consumer must be idempotent ([ADR-0016](0016-scheduler-and-idempotent-worker-jobs.md)).
* Bad, because aio-pika is low level: reconnection is built in, but retry and dead-letter handling are our code and need integration tests.

### Confirmation

Unit tests with an in-memory publisher fake; integration tests with a real RabbitMQ (testcontainers) for confirms, `mandatory` returns, delayed delivery (`x-opt-delivery-time` sent as a 64-bit integer), delivery limits and DLQs, and publish-before-commit ordering.

## Pros and Cons of the Options

### Postgres-based queue

* Good, because no extra service is needed and enqueueing joins the database transaction.
* Bad, because the project chose a dedicated broker for backend communication.

### Pika

* Good, because it is the client of the official tutorials, mature and actively maintained.
* Bad, because it is synchronous (`BlockingConnection` is not thread-safe) and its asyncio adapter is callback-based; reconnection is manual.

### FastStream

* Good, because it offers an in-memory test broker and less boilerplate.
* Bad, because it is still pre-1.0 and adds a framework layer.

### Taskiq, Celery, Dramatiq

* Bad, because Taskiq's retry delay is not honoured by its RabbitMQ broker as configured, Celery has no native async tasks, and Dramatiq is LGPL with a blocking Pika broker.

### Topic exchange

* Good, because new routing keys need no new bindings.
* Bad, because a message with a mistyped key matching no binding can be lost unnoticed.

### Transactional outbox

* Good, because it closes the dual-write gap completely.
* Bad, because it needs an outbox table and a relay process; publish-before-commit plus reconciliation covers the same cases at this scale.

## More Information

* RabbitMQ releases (4.4 native delayed delivery on quorum queues): https://github.com/rabbitmq/rabbitmq-server/releases/tag/v4.4.0
* Delayed message exchange plugin archived: https://github.com/rabbitmq/rabbitmq-delayed-message-exchange
* Quorum queues (delivery limit, dead-lettering): https://www.rabbitmq.com/docs/quorum-queues
* Publisher confirms: https://www.rabbitmq.com/docs/confirms
* Definitions import: https://www.rabbitmq.com/docs/definitions
* aio-pika: https://github.com/mosquito/aio-pika
* Pika: https://github.com/pika/pika and the official tutorials https://github.com/rabbitmq/rabbitmq-tutorials/tree/main/python
* FastStream: https://github.com/ag2ai/faststream
