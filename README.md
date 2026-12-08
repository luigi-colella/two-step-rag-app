# two-step-rag-app

Ask questions in natural language about your Markdown documents. Upload files, chat with them, and get answers that always cite their sources and state whether they are supported by your documents.

> **Status:** under construction. Commands marked _(planned)_ become available as development progresses.

## Current scope

- Markdown files only (`.md`, `.markdown`, UTF-8, up to 5 MB), English content and questions. Plain-text Markdown for now: files with code blocks, tables, HTML or other unsupported elements are rejected at upload ([FM-36 to FM-50](docs/failure-modes.md)).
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

## Quick start

Requirements: Docker Engine 25 or later with the Compose plugin.

```bash
cp .env.example .env              # set POSTGRES_PASSWORD, RABBITMQ_PASSWORD and GOOGLE_API_KEY
docker compose up -d --wait       # build, start, and wait until every service is healthy
docker compose ps --all           # every service healthy; migrate exited (0)
docker compose logs -f api worker scheduler
docker compose down               # stop and remove the containers; data volumes are kept
docker compose down --volumes     # also delete the database and broker data
```

The app is served on http://localhost (Caddy). `migrate` applies the database migrations and exits before the api and worker start.

`compose.override.yaml` is read automatically and adds development conveniences, all bound to `127.0.0.1`: the api on port 8000 (`/api/docs`), Postgres on 5432 and RabbitMQ on 5672 with its management UI on http://localhost:15672. On a server, leave it out with `docker compose -f compose.yaml up -d --wait`. Configuration: [`docs/deployment.md`](docs/deployment.md).

## Development

Requirements: [uv](https://docs.astral.sh/uv/) (it installs Python 3.13), Node.js 24 or later with npm, git, and Docker (the backend tests start PostgreSQL and RabbitMQ with [testcontainers](https://testcontainers-python.readthedocs.io)).

### Setup

```bash
uv sync                                # repository tooling (pre-commit)
uv run pre-commit install              # install the pre-commit and pre-push hooks
uv sync --directory backend            # backend environment
npm --prefix frontend ci               # frontend dependencies
```

### Backend

```bash
cd backend
uv run pytest                          # tests, 100% line and branch coverage required
uv run ruff check                      # lint
uv run ruff format                     # format
uv run pyright                         # type check (strict)
```

Migrations live in `src/two_step_rag_app/db/migrations/`; the models in `src/two_step_rag_app/db/models.py` are their reference, and a test fails when the two differ. With the compose stack running (Postgres published on `localhost:5432` by the override):

```bash
uv run --env-file ../.env alembic upgrade head                               # apply
uv run --env-file ../.env alembic revision --autogenerate -m "add a table"   # create one, then review it
uv run --env-file ../.env alembic check                                      # models and migrations agree
```

### Evaluations

Answer and retrieval quality are measured on a fixed corpus and about 50 questions ([`docs/evals.md`](docs/evals.md)). A run calls Gemini a few hundred times and starts PostgreSQL in Docker; it writes a report to `docs/evals/reports/`:

```bash
cd backend
uv run --env-file ../.env python -m two_step_rag_app.evals   --corpus ../evals/corpus/opensource-guide --questions ../evals/dataset/questions.yaml   --reports ../docs/evals/reports --commit "$(git rev-parse HEAD)" --ref "$(git branch --show-current)"
```

Review the questions and their evidence in the terminal with `uv run python -m two_step_rag_app.evals.review --corpus ../evals/corpus/opensource-guide --questions ../evals/dataset/questions.yaml` (keys: `a` approve, `r` reject, `n` next quote, `q` quit).

The reports on `main` come from the manual **Evaluations** workflow (GitHub → Actions → Evaluations → Run workflow, or `gh workflow run evals.yml -f ref=main -f note="..."`), which commits its report to `main`.

### Frontend

```bash
npm --prefix frontend run dev          # development server; proxies /api to the api on port 8000
npm --prefix frontend run test         # tests, 100% coverage required
npm --prefix frontend run lint         # ESLint
npm --prefix frontend run typecheck    # TypeScript (strict)
npm --prefix frontend run build        # production build
npm --prefix frontend run generate:api # regenerate the API client's types after changing api routes
```

End-to-end tests drive Chromium against the compose stack on http://localhost (set `E2E_BASE_URL` for another address). They upload, replace and delete Documents whose names start with `e2e-`, and delete them afterwards. The chat tests need the stack started with deterministic fake models (`FAKE_AI_MODELS=true`, [ADR-0032](docs/adr/0032-fake-ai-models-for-end-to-end-tests.md)), as CI does:

```bash
npm --prefix frontend exec playwright install chromium   # once
FAKE_AI_MODELS=true docker compose up -d --build --wait
npm --prefix frontend run e2e
```

### Quality gate

```bash
uv run pre-commit run --all-files --hook-stage pre-push
```

The pre-commit hook runs ruff, file checks and gitleaks on staged changes. The pre-push hook runs the full deterministic suite — both linters and type checkers, both test suites with coverage, and gitleaks over the whole history — and blocks the push when anything fails. CI runs the same checks on every push to `main`.

The pre-push hook also regenerates the API client's types and fails when they change; commit the regenerated `frontend/openapi.json` and `frontend/src/api/schema.ts`. CI additionally runs the end-to-end tests on the compose stack. Evaluations never run in the gate or in CI: they are started by hand (see Evaluations above).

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
