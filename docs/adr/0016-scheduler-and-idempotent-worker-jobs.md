---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Scheduler and idempotent worker jobs

## Context and Problem Statement

Some failures are not signalled by any event: a document whose ingest message was lost, a worker that could not record a failure, broker state lost during maintenance, pending uploads that were never confirmed. Something must periodically compare expected and actual state. Who decides when jobs run, who runs them, and how do we keep them safe to repeat?

## Decision Drivers

* Self-healing without manual intervention.
* A clear split of responsibilities: deciding *when* vs doing the work.
* The worker exposes no HTTP endpoint.
* Jobs must be safe under duplicates, concurrent workers, crashes and long outages.
* Scalable to future periodic jobs.

## Considered Options

* A dedicated `scheduler` service that publishes jobs; the worker executes them
* `pg_cron` inside Postgres
* No scheduler: lazy cleanup during requests, per-upload delayed messages and a manual Retry

## Decision Outcome

Chosen option: "A dedicated `scheduler` service", because it is the robust and scalable option and keeps all work in the worker.

**Scheduler**

* APScheduler 3.11 (`AsyncIOScheduler`), jobs defined in code, `coalesce=True`, `misfire_grace_time` set.
* No database access: it only publishes messages to job-specific queues ([ADR-0015](0015-messaging-with-rabbitmq-and-aio-pika.md)).
* Each message carries an idempotency key (`<queue>:<scheduled slot>`), `scheduled_at`, and `expiration` equal to the job interval, so jobs never pile up while the worker is down.

**Jobs in v1** (intervals configurable, default 15 minutes):

| Queue | Work done by the worker |
|---|---|
| `scheduler.documents.reconcile` | Republish to `api.documents.ingest` documents left `pending` or `processing` longer than a threshold; mark `failed` those past the maximum attempts or dead-lettered. |
| `scheduler.uploads.purge-expired` | Delete pending uploads whose `expires_at` has passed. |

**Worker robustness**

* The idempotency key is inserted into `job_runs` (`UNIQUE`) in the same transaction as the work; an existing key means "already done": skip and ack.
* Ack only after commit; redelivery after a crash repeats state-based work safely.
* Scheduler queues use RabbitMQ single-active-consumer and prefetch 1, so only one worker processes them at a time.
* The worker skips messages whose `scheduled_at` is older than one interval.
* Liveness: the worker updates a heartbeat file on every loop; the Docker healthcheck (`python -m base_langchain_rag.worker.healthcheck`) checks its age. No web server runs in the worker.
* The api's `/readyz` reports degraded when RabbitMQ consumers are missing or a job has not run for more than two intervals (from `job_runs`).

**When to add jobs.** New periodic needs (data retention, external source sync, throttled re-indexing, quota-reset retries) become new scheduler queues and worker handlers.

### Consequences

* Good, because stuck documents and expired uploads are repaired without user action, including after loss of broker state.
* Good, because the expiry rule in force is always the current configuration.
* Bad, because the stack has one more service.

### Confirmation

Failure-mode tests: duplicate scheduled job, stale scheduled job, worker crash during a job, scheduler down (`/readyz` degraded), document stuck after a lost message.

## Pros and Cons of the Options

### pg_cron

* Good, because it runs one instance of each job at a time with no extra service.
* Bad, because SQL cannot publish to RabbitMQ, so reconciliation could only mark documents failed, not republish them.
* Bad, because it is not in the `pgvector/pgvector` image (needs `shared_preload_libraries` and a custom image), its run history must be purged by another job, managed Postgres support varies, and SQL logic sits outside Python test coverage.

### No scheduler

* Good, because it has the fewest moving parts.
* Bad, because lost messages, broker state loss and never-confirmed uploads containing unsanitized content are repaired only manually or not at all, and delayed messages cannot apply a changed expiry rule.

## More Information

* APScheduler (3.x stable; 4.0 is a pre-release not for production): https://pypi.org/project/APScheduler and https://raw.githubusercontent.com/agronholm/apscheduler/HEAD/README.rst
* RabbitMQ single active consumer: https://www.rabbitmq.com/docs/consumers#single-active-consumer
* RabbitMQ message TTL: https://www.rabbitmq.com/docs/ttl
* pg_cron: https://github.com/citusdata/pg_cron
