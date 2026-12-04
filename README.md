# two-step-rag-app

Ask questions in natural language about your Markdown documents. Upload files, chat with them, and get answers that always cite their sources and state whether they are supported by your documents.

> **Status:** under construction. Commands marked _(planned)_ become available as development progresses.

## Current scope

- Markdown files only (`.md`, `.markdown`, UTF-8, up to 5 MB), English content and questions.
- One shared document library; a single user; **no authentication** — restrict network access when deploying.
- Every answer carries an Answer Status: **Supported**, **Unsupported** or **Not found**.

Planned for later versions: authentication and workspaces, more input formats.

## Architecture

```mermaid
flowchart LR
  user([Browser]) -->|HTTPS| caddy[caddy]
  caddy -->|/api| api[api<br/>FastAPI + LangGraph]
  api --> pg[(postgres<br/>pgvector)]
  api -->|api.documents.ingest| mq{{rabbitmq}}
  scheduler[scheduler] -->|scheduler.*| mq
  mq --> worker[worker]
  worker --> pg
  api --> gemini[[Gemini API]]
  worker --> gemini
  api -.-> langsmith[[LangSmith]]
```

Details: [`docs/architecture.md`](docs/architecture.md).

| Area | Technology |
|---|---|
| Backend | Python 3.13, FastAPI, LangChain, LangGraph, SQLAlchemy, Alembic |
| Retrieval | PostgreSQL 17 + pgvector, hybrid search (vector + full-text) |
| Models | Gemini via `langchain-google-genai` |
| Messaging | RabbitMQ 4.4 (aio-pika), APScheduler |
| Frontend | React, TypeScript, Vite, Cloudscape |
| Observability | LangSmith (optional), JSON logs, health endpoints |

## Quick start _(planned)_

```bash
cp .env.example .env          # fill in the API keys
docker compose up -d          # start the stack
docker compose ps             # every service should be healthy
docker compose logs -f api worker scheduler
docker compose down           # stop
```

## Development _(planned)_

```bash
# Backend
cd backend && uv sync
uv run pytest                                   # tests with coverage
uv run alembic upgrade head                     # apply migrations
uv run alembic revision --autogenerate -m "…"   # new migration

# Frontend
npm --prefix frontend install
npm --prefix frontend run dev
npm --prefix frontend run test
npm --prefix frontend run build

# Quality gate (run before every push)
uv run pre-commit run --all-files --hook-stage pre-push
```

The commands for regenerating the TypeScript API client and for triggering the evaluation workflow are added in their phases.

## Documentation

| Document | Content |
|---|---|
| [`docs/adr/`](docs/adr/README.md) | Architecture Decision Records |
| [`docs/architecture.md`](docs/architecture.md) | Services, queues, flows |
| [`docs/glossary.md`](docs/glossary.md) | Domain language |
| [`docs/failure-modes.md`](docs/failure-modes.md) | Failure-mode catalogue and tests |
| [`docs/deployment.md`](docs/deployment.md) | Deploying and operating the stack |
| [`docs/evals.md`](docs/evals.md) | Measuring answer quality; reports in [`docs/evals/reports/`](docs/evals/reports/) |
| [`AGENTS.md`](AGENTS.md) | Instructions for coding agents |

## Contributing

Trunk-based development: commit on `main`, run the quality gate, push; CI runs on every push to `main`. Read the ADRs before changing an area they cover.
