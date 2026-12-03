---
status: accepted
date: 2026-12-03
decision-makers: project maintainer
---

# Portable docker compose stack

## Context and Problem Statement

The system must run locally and in production on any infrastructure. Should we build on a specific cloud's managed services or on portable containers?

## Decision Drivers

* Portability: the same artefacts run on a developer machine, a VM on any cloud, or managed equivalents.
* No vendor lock-in in application code.
* Local environment equal to production.
* Hybrid (vector + full-text) search, Python ML libraries and 5 MB uploads must be supported.

## Considered Options

* Portable containers orchestrated with docker compose
* Cloudflare-native (Workers, D1, Vectorize, R2, Queues, Containers)
* AWS-native (ECS/Lambda, RDS, S3, SQS, Cognito, Bedrock)

## Decision Outcome

Chosen option: "Portable containers orchestrated with docker compose", because it is the only option that runs identically everywhere and keeps application code free of provider bindings.

Services: `caddy` (entrypoint, TLS, static SPA), `api`, `worker`, `scheduler` (one Python image), `postgres` (pgvector), `rabbitmq`, `migrate` (one-shot). See [`docs/architecture.md`](../architecture.md).

### Consequences

* Good, because a deployment is `docker compose up -d` on any host; Postgres can be swapped for a managed one through configuration.
* Good, because integration tests run against the same images.
* Bad, because scaling beyond one host needs a different orchestrator (for example Kubernetes); the images stay the same.
* Bad, because backups, TLS and host security are the operator's responsibility.

### Confirmation

CI builds the images and runs the end-to-end tests against the compose stack.

## Pros and Cons of the Options

### Cloudflare-native

* Good, because it is serverless at the edge with little to operate.
* Bad, because Vectorize has no keyword or hybrid search, so fusion with D1 FTS5 would be custom code.
* Bad, because Workers have 128 MB of memory per isolate: parsing and Python ML need Containers.
* Bad, because the managed AI Search caps files at 4 MiB.
* Bad, because code is tied to Cloudflare bindings.

### AWS-native

* Good, because Aurora PostgreSQL with pgvector and tsvector supports hybrid search.
* Bad, because code is tied to AWS services (Cognito, SQS, Bedrock).
* Bad, because the LocalStack Community edition was discontinued on 2026-03-23 and the free Hobby tier is non-commercial and excludes Cognito, RDS, Bedrock and ECS, so local emulation needs substitutes anyway.

## More Information

* Cloudflare limits: https://developers.cloudflare.com/workers/platform/limits/, https://developers.cloudflare.com/vectorize/platform/limits/, https://developers.cloudflare.com/ai-search/platform/limits-pricing/
* LocalStack licensing: https://blog.localstack.cloud/2026-upcoming-pricing-changes/, https://docs.localstack.cloud/aws/licensing/
* Aurora hybrid search: https://docs.aws.amazon.com/AmazonRDS/latest/AuroraUserGuide/AuroraPostgreSQL.VectorDB.html
