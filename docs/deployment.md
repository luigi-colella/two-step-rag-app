# Deployment

How to run base-langchain-rag on a server and keep it running. The services and their roles are described in [`architecture.md`](architecture.md).

## Target

Any Linux host with Docker Engine 25 or later and the Compose plugin ([ADR-0005](adr/0005-portable-docker-compose-stack.md)). The whole application is `compose.yaml`: Caddy, the api, the worker, the scheduler, PostgreSQL with pgvector, RabbitMQ and the one-shot `migrate`. It runs on one host; the api must stay a single container (see [Configuration](#configuration)).

## Prerequisites and sizing

* **Network.** Inbound: ports 80 and 443 (TCP, and UDP 443 for HTTP/3) when Caddy serves a public domain; only the port of `HTTP_PORT` otherwise. Outbound: HTTPS to the Gemini API (`generativelanguage.googleapis.com`), to LangSmith when tracing is on, and to Let's Encrypt when Caddy manages a certificate. Nothing else needs to be reachable: Postgres, RabbitMQ and the api are only on the stack's internal network.
* **Memory and CPU.** Idle, the six long-running containers use about 600 MB together (RabbitMQ about 200 MB, api and worker about 130 MB each). Two vCPUs and 2 GB of memory are a comfortable minimum for a single team; the models run at Google, so the host does no inference.
* **Disk.** About 2 GB for the images. The database grows with the Documents: each Chunk (at most 1,500 characters) stores its text, a 768-dimension vector (3 KB) and index entries, roughly 10 KB in all, so 1 MB of Markdown takes in the order of 10 MB. Conversations add a few kilobytes per Answer.
* **Gemini.** A Gemini API key; see [Gemini API key and data use](#gemini-api-key-and-data-use).

## Configuration

`docker compose` reads `.env` next to `compose.yaml`; `.env.example` lists every variable with its default. Each service receives only the variables it needs: the scheduler, for example, gets no database credentials. Restrict the file to its owner (`chmod 600 .env`).

- `POSTGRES_PASSWORD` and `RABBITMQ_PASSWORD` are required. Use long random values (for example `openssl rand -hex 32`).
- `GOOGLE_API_KEY` is required: the worker embeds every Document, and the api embeds every Question and runs the Gemini chat model, through the Gemini API ([ADR-0006](adr/0006-gemini-models-through-langchain.md)).
- `CHAT_MODEL` (default `google_genai:gemini-3.5-flash-lite`) is the model that rewrites follow-up Questions and writes the Answers, in LangChain's `<provider>:<model>` notation. The default is a light model, chosen for latency, cost and request quotas; a larger model (for example `google_genai:gemini-3.8-flash`) may cite and abstain more reliably, which LangSmith evaluations on the deployment's own Questions show ([`docs/evals.md`](evals.md)). Another provider needs its LangChain integration package in the backend image and its own credentials in the api's environment; the api refuses to start with an unknown provider or a missing package. Each Answer records the model that wrote it. The embedding model is not configurable: changing it means re-indexing every Document.
- `RETRIEVAL_MIN_SIMILARITY` (default 0.60) and `RETRIEVAL_TOP_K` (default 6) set the retrieval cutoff ([ADR-0030](adr/0030-retrieval-cutoff-on-similarity-or-keyword-match.md)): raise the similarity to answer "Not found" more often, lower it to let weaker matches reach the model.
- `RECONCILE_INTERVAL_SECONDS` and `PURGE_EXPIRED_INTERVAL_SECONDS` (default 900) are the intervals of the scheduled maintenance Jobs ([ADR-0016](adr/0016-scheduler-and-idempotent-worker-jobs.md)); the api, the worker and the scheduler must agree on them, which `compose.yaml` ensures. `DOCUMENTS_STUCK_AFTER_SECONDS` (default 900) is the time after which a Document in ingestion can be retried by the user and is queued again by reconciliation; keep it above `INGEST_TIMEOUT_SECONDS` plus the longest retry backoff (80 seconds with the default `INGEST_MAX_ATTEMPTS`, never more than 10 minutes), or reconciliation may queue again a Document that is only waiting for its retry (harmless, but it counts an extra attempt).
- `INGEST_CONCURRENCY` (default 1) is the number of Documents the worker indexes at the same time; raise it only if the Gemini quota allows. `INGEST_MAX_ATTEMPTS` (default 5) bounds the retries after rate limits and timeouts, and `INGEST_TIMEOUT_SECONDS` (default 300) the time of one try.
- `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` take effect when the `postgres-data` volume is first created; changing them later requires changing the role in Postgres too.
- The RabbitMQ user is written at every broker start from `RABBITMQ_USER` and `RABBITMQ_PASSWORD` (stored hashed). A node that imports definitions at boot creates no default user, and the committed `infra/rabbitmq/definitions.json` holds only the topology, never credentials; `infra/rabbitmq/entrypoint.sh` adds the user next to it.
- `SITE_ADDRESS`, `HTTP_PORT` and `HTTPS_PORT` configure Caddy: see [TLS](#tls).
- `IMAGE_TAG` (default `local`) tags the images `docker compose` builds, so a previous build can be kept beside a new one.
- Rate limits are counted per client address in the api's memory ([ADR-0028](adr/0028-per-ip-rate-limits-in-the-api.md)): `RATE_LIMIT_API` for every `/api` route, `RATE_LIMIT_UPLOADS` for the routes that lead to embedding calls. They reset when the api restarts and assume a single api container.
- The api learns the client's address from the `X-Forwarded-For` header set by Caddy, and `compose.yaml` trusts that header from any peer (`FORWARDED_ALLOW_IPS=*`). Never publish the api's port beyond `127.0.0.1` with that setting, or clients can choose the address they are counted under.
- Caddy refuses request bodies over 6 MB on `/api`, so oversized uploads never reach the api.
- Answers stream over server-sent events through Caddy, which flushes `/api` responses at once. A run that answers a Question lives in the api process, so the api runs as one process (one container, uvicorn without workers). Stopping the api fails the Questions being answered (users are asked to ask again) and closes open event streams after 5 seconds; clients reconnect and replay what they missed.
- `FAKE_AI_MODELS` is for end-to-end tests only ([ADR-0032](adr/0032-fake-ai-models-for-end-to-end-tests.md)): leave it empty in a deployment, or every Answer is a fixed text.

`compose.override.yaml` is for development: it publishes the api, Postgres and RabbitMQ on `127.0.0.1`. On a server, leave it out by passing `-f compose.yaml` to every command, or put `COMPOSE_FILE=compose.yaml` in `.env` so that plain `docker compose` reads only `compose.yaml`.

### Managed PostgreSQL

The services reach the database at `POSTGRES_HOST` and `POSTGRES_PORT`, which `compose.yaml` sets to the bundled `postgres` service. A managed PostgreSQL 17 with the `vector` extension available can replace it with an extra compose file, for example `compose.managed-db.yaml`:

```yaml
x-managed-database: &managed-database
  POSTGRES_HOST: db.example.com
  POSTGRES_PORT: "5432"

services:
  api:
    environment: *managed-database
  worker:
    environment: *managed-database
  migrate:
    environment: *managed-database
    depends_on: !reset {}
  postgres:
    profiles: [bundled-database]   # never started
```

Start it with `COMPOSE_FILE=compose.yaml:compose.managed-db.yaml` in `.env` (the `!reset` tag needs Docker Compose 2.24 or later). The database user needs the right to create tables and, on the first migration, the `vector` extension (or an administrator creates it first). `POSTGRES_DB`, `POSTGRES_USER` and `POSTGRES_PASSWORD` in `.env` then name the managed database and its user.

## First start

```bash
cp .env.example .env && chmod 600 .env        # then set the passwords and GOOGLE_API_KEY
docker compose -f compose.yaml up -d --wait   # build, start, wait until every service is healthy
docker compose -f compose.yaml ps --all       # every service healthy; migrate exited (0)
```

`migrate` applies the Alembic migrations and exits with status 0; `api` and `worker` start only after it succeeds, so an upgrade runs its migrations before the new code. `--wait` returns when every service is healthy.

## Operating

```bash
docker compose -f compose.yaml logs -f api worker scheduler   # JSON logs; api lines carry the request id
docker compose -f compose.yaml exec api python -c "import urllib.request; print(urllib.request.urlopen('http://127.0.0.1:8000/readyz').read().decode())"
docker compose -f compose.yaml restart worker                 # one service
docker compose -f compose.yaml down                           # stop; the volumes and their data are kept
```

Health endpoints are served by the api and not exposed through Caddy. `/healthz` answers while the api process runs. `/readyz` answers 503 `degraded`, naming the failed checks, when the database or the broker is unreachable, while the worker is down (`consumers`) or when a scheduled Job has not run for two intervals (`scheduled_jobs`, for example while the scheduler is down). Every long-running container restarts by itself unless it was stopped (`restart: unless-stopped`).

While the worker is down, uploads are accepted and wait as `pending`; the worker indexes them when it starts again. A Document stuck in ingestion for longer than `DOCUMENTS_STUCK_AFTER_SECONDS` is queued again by reconciliation and can be retried from the Documents page. A Document whose ingestion failed shows its reason and a Retry action.

Conversations are kept until a user deletes one from the chat page. Deleting removes its Questions, Answers, Citations and stored stream events in one transaction and keeps only a row with its id and dates, so that old links say it was deleted ([ADR-0036](adr/0036-conversation-deletion.md)). Nothing removes Conversations automatically.

## TLS

By default Caddy serves plain HTTP on every host name (`SITE_ADDRESS=:80`), which suits a host reached through a VPN or a TLS-terminating load balancer.

To serve a public domain over HTTPS, point the domain's DNS record at the host, set `SITE_ADDRESS` to the domain (for example `rag.example.com`) and restart Caddy. Caddy obtains a certificate from Let's Encrypt, renews it, and redirects HTTP to HTTPS; ports 80 and 443 must be reachable from the internet for the certificate challenge. Certificates are kept in the `caddy-data` volume: keep it across restarts, or every start asks the certificate authority again and may hit its rate limits. `HTTP_PORT` and `HTTPS_PORT` change the published host ports, but automatic certificates need the standard ones.

Behind another reverse proxy or load balancer, Caddy sees that proxy's address as the client's, so every user shares one rate-limit counter. Caddy ignores an incoming `X-Forwarded-For` header unless the request comes from a trusted proxy: add the proxy's addresses as `trusted_proxies static <ranges>` in a `servers` block of the global options in `infra/caddy/Caddyfile`.

## Gemini API key and data use

The worker sends the text of every Document, and the api every Question, the retrieved Chunks and the conversation history, to Google's Gemini API ([ADR-0006](adr/0006-gemini-models-through-langchain.md)). Google's [Gemini API terms](https://ai.google.dev/gemini-api/terms) distinguish two cases:

* **Unpaid quota** (an API key of a Cloud project without an active billing account): Google uses prompts and responses to improve its products, and human reviewers may read them. Do not use it for confidential or personal data. Applications offered to users in the European Economic Area, Switzerland or the United Kingdom must use paid services.
* **Paid services** (an API key of a Cloud project with an active Cloud Billing account): Google does not use prompts and responses to improve its products; it logs them for a limited time to detect abuse.

Create a key for this deployment only and restrict it to the Gemini API. Quotas apply per Cloud project: when one is exhausted, ingestion retries with backoff and then fails the Document (FM-13), and a Question fails with "The AI service quota is exhausted, try again later" (FM-32). Rotating the key means changing `GOOGLE_API_KEY` and running `docker compose -f compose.yaml up -d` again.

## Tracing with LangSmith

Tracing is off by default. Set `LANGSMITH_TRACING=true` and `LANGSMITH_API_KEY` to send a trace of every Question (each graph step, its prompts, retrieved Chunks and outputs) to LangSmith ([ADR-0019](adr/0019-observability-with-langsmith.md)). `LANGSMITH_ENDPOINT` defaults to the EU region (`https://eu.api.smith.langchain.com`); `LANGSMITH_PROJECT` names the project the traces go to. Traces contain document text and Questions and leave the deployment; deleting a Conversation does not delete its traces, which LangSmith keeps until their retention ends. Online evaluations are off unless configured in LangSmith; evaluating answer quality on the traces: [`docs/evals.md`](evals.md).

### Retention

LangSmith keeps each trace for the period of its [retention tier](https://docs.langchain.com/langsmith/usage-and-billing), then deletes it: base (14 days) or extended (several months). A trace moves to extended retention when an online evaluator or an automation rule with retention extension matches it, or when feedback sent through the API asks for it; extension is on by default for new evaluators and rules. Keep it off on each evaluator and rule unless traces must be kept longer ([ADR-0019](adr/0019-observability-with-langsmith.md)), or disable extended retention for the whole workspace. Traces added to a dataset become dataset examples, which are kept until they are deleted.

## Backups

All application data is in PostgreSQL: Documents, Chunks with their vectors, Pending Uploads, Conversations with their Citations, answer runs and the scheduler's `job_runs`. Back it up with `pg_dump`:

```bash
docker compose -f compose.yaml exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > backup.dump
```

Restore into a running stack with the application stopped, so that nothing writes meanwhile:

```bash
docker compose -f compose.yaml stop caddy api worker scheduler
docker compose -f compose.yaml exec -T postgres sh -c 'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists --no-owner' < backup.dump
docker compose -f compose.yaml up -d --wait
```

RabbitMQ needs no backup. Its topology is `infra/rabbitmq/definitions.json`, imported at every start, and its user is written from `.env`. The messages it holds are recoverable: a lost ingest job leaves its Document `pending` or `processing`, and reconciliation queues it again once it is stuck (FM-21); scheduled Jobs are published again at the next slot. The `caddy-data` volume holds the TLS certificates, which Caddy obtains again if it is lost.

## Upgrades and rollbacks

```bash
docker compose -f compose.yaml exec -T postgres sh -c 'pg_dump -U "$POSTGRES_USER" -d "$POSTGRES_DB" --format=custom' > before-upgrade.dump
git pull                                                   # or check out the release to run
docker compose -f compose.yaml up -d --build --wait
```

`up --build` rebuilds the images, runs `migrate` and restarts the services whose image or configuration changed. Questions being answered while the api restarts fail and are asked again by the user (FM-56); Documents in ingestion are redelivered to the new worker (FM-19). Compare `.env.example` with `.env` after an upgrade: new variables have defaults, but may deserve a value.

Migrations only move the database forward. To roll back, check out the previous version, set `IMAGE_TAG` to the tag of its images if they were kept (or let `--build` build them again), restore the dump taken before the upgrade as shown in [Backups](#backups), and start the stack. Data written after the upgrade is lost.

## Security

* **No authentication.** Anyone who reaches the application can read, upload and delete every Document and read and delete every Conversation. Restrict who reaches ports 80 and 443: a firewall that admits known addresses, a VPN, or an authenticating reverse proxy in front of Caddy.
* **Secrets.** `.env` holds the passwords and API keys; it is git-ignored and readable by its owner only. Postgres, RabbitMQ and the api are not published on a server (keep `compose.override.yaml` out); the RabbitMQ management UI is reachable only from the host through the development override.
* **Containers.** The backend image runs as an unprivileged user. Caddy sets `X-Content-Type-Options` and `Referrer-Policy` and drops its `Server` header.
* **Content.** `<script>` elements are removed from uploads after the user confirms ([ADR-0013](adr/0013-script-removal-at-upload.md)), and the document view shows Markdown and HTML as text, never rendered. Instructions written inside a Document are passed to the model as data (FM-27); whether a model follows them anyway can be checked with LangSmith evaluations.
* **Abuse.** Per-address rate limits protect the Gemini quota ([ADR-0028](adr/0028-per-ip-rate-limits-in-the-api.md)); Caddy refuses bodies over 6 MB.
* **Data leaving the host.** Document text and Questions go to Google ([Gemini API key and data use](#gemini-api-key-and-data-use)) and, with tracing on, to LangSmith ([Tracing with LangSmith](#tracing-with-langsmith)).
