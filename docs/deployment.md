# Deployment

> Status: outline, completed as the corresponding features land.

## Target

Any Linux host with Docker Engine and the Compose plugin ([ADR-0005](adr/0005-portable-docker-compose-stack.md)). Postgres can be replaced by a managed PostgreSQL 17 with the pgvector extension through configuration.

## Sections to complete

- Prerequisites and sizing.
- Configuration: every variable in `.env.example`, secrets handling.
- First start: `docker compose up -d`, migrations, health checks (`/healthz`, `/readyz`).
- TLS with Caddy and a public domain.
- Gemini API keys and data-use terms: content sent to Google; use a quota whose terms exclude using data to improve Google's products for confidential documents ([ADR-0006](adr/0006-gemini-models-through-langchain.md)).
- LangSmith: enabling tracing, EU region, retention settings, optional online evaluations ([ADR-0019](adr/0019-observability-with-langsmith.md)).
- Backups of Postgres; RabbitMQ definitions.
- Upgrades and rollbacks.
- Security notes: the application has no authentication in its current scope; restrict network access as needed.
