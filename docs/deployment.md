# Deployment

> Status: outline, completed as the corresponding features land.

## Target

Any Linux host with Docker Engine and the Compose plugin ([ADR-0005](adr/0005-portable-docker-compose-stack.md)). Postgres can be replaced by a managed PostgreSQL 17 with the pgvector extension through configuration.

## Configuration

`docker compose` reads `.env` next to `compose.yaml`; `.env.example` lists every variable with its default. Each service receives only the variables it needs: the scheduler, for example, gets no database credentials.

- `POSTGRES_PASSWORD` and `RABBITMQ_PASSWORD` are required. Use long random values.
- `GOOGLE_API_KEY` is required: the worker embeds every Document through the Gemini API ([ADR-0006](adr/0006-gemini-models-through-langchain.md)). Document text is sent to Google; for confidential documents use a quota whose terms exclude using data to improve Google's products.
- `RECONCILE_INTERVAL_SECONDS` and `PURGE_EXPIRED_INTERVAL_SECONDS` (default 900) are the intervals of the scheduled maintenance Jobs ([ADR-0016](adr/0016-scheduler-and-idempotent-worker-jobs.md)); the api, the worker and the scheduler must agree on them, which `compose.yaml` ensures. `DOCUMENTS_STUCK_AFTER_SECONDS` (default 900) is the time after which a Document in ingestion can be retried by the user and is queued again by reconciliation; keep it above `INGEST_TIMEOUT_SECONDS` plus the longest retry backoff (80 seconds with the default `INGEST_MAX_ATTEMPTS`, never more than 10 minutes), or reconciliation may queue again a Document that is only waiting for its retry (harmless, but it counts an extra attempt).
- `INGEST_CONCURRENCY` (default 1) is the number of Documents the worker indexes at the same time; raise it only if the Gemini quota allows. `INGEST_MAX_ATTEMPTS` (default 5) bounds the retries after rate limits and timeouts, and `INGEST_TIMEOUT_SECONDS` (default 300) the time of one try.
- `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` take effect when the `postgres-data` volume is first created; changing them later requires changing the role in Postgres too.
- The RabbitMQ user is written at every broker start from `RABBITMQ_USER` and `RABBITMQ_PASSWORD` (stored hashed). A node that imports definitions at boot creates no default user, and the committed `infra/rabbitmq/definitions.json` holds only the topology, never credentials; `infra/rabbitmq/entrypoint.sh` adds the user next to it.
- `SITE_ADDRESS` set to a domain name makes Caddy obtain and renew a TLS certificate; ports 80 and 443 must then be reachable from the internet.
- Rate limits are counted per client address in the api's memory ([ADR-0028](adr/0028-per-ip-rate-limits-in-the-api.md)): `RATE_LIMIT_API` for every `/api` route, `RATE_LIMIT_UPLOADS` for the routes that lead to embedding calls. They reset when the api restarts and assume a single api container.
- The api learns the client's address from the `X-Forwarded-For` header set by Caddy, and `compose.yaml` trusts that header from any peer (`FORWARDED_ALLOW_IPS=*`). Never publish the api's port beyond `127.0.0.1` with that setting, or clients can choose the address they are counted under.
- Caddy refuses request bodies over 6 MB on `/api`, so oversized uploads never reach the api.

## First start

```bash
docker compose -f compose.yaml up -d --wait   # without the development override
docker compose -f compose.yaml ps --all
```

`migrate` applies the Alembic migrations and exits with status 0; `api` and `worker` start only after it succeeds, so an upgrade runs its migrations before the new code. `--wait` returns when every service is healthy.

Health endpoints are served by the api and not exposed through Caddy: `docker compose exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/readyz').read().decode())"`. `/readyz` answers 503 `degraded` while the worker is down (`consumers`) or when a scheduled Job has not run for two intervals (`scheduled_jobs`, for example while the scheduler is down).

## Sections to complete

- Prerequisites and sizing.
- TLS with Caddy and a public domain.
- Gemini API keys and data-use terms: content sent to Google; use a quota whose terms exclude using data to improve Google's products for confidential documents ([ADR-0006](adr/0006-gemini-models-through-langchain.md)).
- LangSmith: enabling tracing, EU region, retention settings, optional online evaluations ([ADR-0019](adr/0019-observability-with-langsmith.md)).
- Backups of Postgres; RabbitMQ definitions.
- Upgrades and rollbacks.
- Security notes: the application has no authentication in its current scope; restrict network access as needed.
