---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Observability with LangSmith

## Context and Problem Statement

We need to see what the RAG pipeline does (inputs, retrieved chunks, prompts, outputs, latency, errors) and whether the services are healthy. Which tools do we use?

## Decision Drivers

* First-party integration with the LangChain ecosystem.
* Tracing usable from day one with no extra services to operate.
* The application must work with tracing switched off.
* Service health visible to Docker and to operators.

## Considered Options

* LangSmith for LLM tracing; JSON logs and health endpoints for services
* Langfuse (self-hosted)
* Arize Phoenix (self-hosted)
* A generic OpenTelemetry backend

## Decision Outcome

Chosen option: "LangSmith for LLM tracing; JSON logs and health endpoints for services", because LangSmith traces LangChain and LangGraph natively and also hosts the evaluation datasets and experiments ([ADR-0020](0020-evaluations-with-langsmith-and-openevals.md)).

* Tracing is enabled through environment variables (`LANGSMITH_TRACING`, `LANGSMITH_API_KEY`, endpoint); the EU region is the documented default.
* Retention extension on evaluators and automation rules stays off unless the operator decides otherwise.
* Online evaluations on production traffic are documented in [`docs/deployment.md`](../deployment.md) and off by default.
* Services log JSON to stdout with a request id.
* The api exposes `/healthz` (process alive) and `/readyz` (database, RabbitMQ consumers, job freshness; see [ADR-0016](0016-scheduler-and-idempotent-worker-jobs.md)).

### Consequences

* Good, because traces show each graph node with its inputs and outputs.
* Bad, because traces contain document text and questions and leave the deployment for LangSmith's cloud; operators decide whether to enable tracing.
* Bad, because self-hosting LangSmith requires an Enterprise plan.

### Confirmation

Tests assert that the app starts and answers with tracing disabled; `/readyz` has a failure-mode test for each dependency.

## Pros and Cons of the Options

### Langfuse

* Good, because it is MIT-licensed (core) with online LLM-as-judge, datasets and prompt management.
* Bad, because self-hosting runs six components (web, worker, Postgres, ClickHouse, Redis, object storage), its docs set a 16 GiB VM minimum and describe docker compose as for testing only.

### Arize Phoenix

* Good, because it is a single container and can use Postgres.
* Bad, because it is Elastic License 2.0 and has no online evaluation of live traces in the open-source edition.

### Generic OpenTelemetry backend

* Good, because it has the least lock-in.
* Bad, because evaluation features would have to be built.

## More Information

* LangSmith pricing and plans: https://www.langchain.com/pricing
* LangSmith self-hosting: https://docs.langchain.com/langsmith/self-hosted
* LangSmith with OpenTelemetry: https://docs.langchain.com/langsmith/trace-with-opentelemetry
* Langfuse self-hosting: https://langfuse.com/self-hosting/deployment/docker-compose
* Phoenix self-hosting: https://arize.com/docs/phoenix/self-hosting
