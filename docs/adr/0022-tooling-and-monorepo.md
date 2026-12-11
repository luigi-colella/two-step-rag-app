---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Tooling and monorepo

## Context and Problem Statement

The project has a Python backend (api, worker, scheduler), a React frontend, evaluation assets, infrastructure configuration and documentation. How is the repository organised and which tools build and check it?

## Decision Drivers

* One place for code, configuration, decisions and docs.
* Atomic changes across backend and frontend (API contract).
* Fast, widely used tools with strict type checking.

## Considered Options

* One monorepo with uv, ruff, pyright, Vite, TypeScript and an OpenAPI-generated client
* Separate repositories for backend and frontend

## Decision Outcome

Chosen option: "One monorepo", because a single pull request can change the API and its client together.

Layout:

```
backend/    Python package base_langchain_rag (api, worker, scheduler, rag, ingestion, messaging, streaming, db)
frontend/   React + TypeScript SPA
evals/      evaluation corpus, dataset and evaluators
infra/      Caddy and RabbitMQ configuration
docs/       ADRs, glossary, architecture, failure modes, deployment, evaluations
```

Tools:

* Python 3.13 with uv (dependencies and environments), ruff (lint and format), pyright in strict mode.
* Vite + React + TypeScript in strict mode.
* The TypeScript API client is generated from FastAPI's OpenAPI schema; the generated code is not edited by hand.

### Consequences

* Good, because backend and frontend cannot drift apart unnoticed.
* Bad, because CI must handle two toolchains.

### Confirmation

CI fails when the generated client is out of date with the OpenAPI schema.
