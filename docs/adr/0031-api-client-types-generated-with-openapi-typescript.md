---
status: accepted
date: 2026-12-06
decision-makers: project maintainer
---

# API client types generated with openapi-typescript

## Context and Problem Statement

[ADR-0022](0022-tooling-and-monorepo.md) requires a TypeScript API client generated from FastAPI's OpenAPI schema, and CI to fail when it is out of date, but names no generator. The frontend uses TypeScript 6 in strict mode. Which generator do we use, what do we commit, and how is the client checked?

## Decision Drivers

* Security: the generator runs on every developer machine and in CI; its dependency tree must have no known vulnerabilities.
* Little generated runtime code: generated code is excluded from linting, and the runtime is better a small, tested library than code we cannot edit.
* Works with the project's TypeScript version.
* Maturity and a permissive licence.
* The check runs without a running stack, database or credentials.

## Considered Options

* `openapi-typescript` (types only) with `openapi-fetch` (a typed `fetch` wrapper)
* `@hey-api/openapi-ts` (types, SDK functions and its own fetch client; the generator named in FastAPI's documentation)
* `orval`

## Decision Outcome

Chosen option: "`openapi-typescript` with `openapi-fetch`", because only types are generated, the runtime is a small library, and its dependency tree had no known vulnerability when this was decided, while `@hey-api/openapi-ts` 0.99 pulled in dependencies with critical and high advisories.

* `python -m base_langchain_rag.api.openapi PATH` writes the api's OpenAPI document with placeholder settings and fake models: no service, credential or network is needed. Operation ids are the route functions' names (`list_documents`).
* `frontend/openapi.json` (the document) and `frontend/src/api/schema.ts` (the generated types) are committed. `npm --prefix frontend run generate:api` regenerates both; `frontend/scripts/generate-api-types.ts` maps `format: binary` to `Blob`, so uploads are typed as files.
* The pre-push hook `api-client` regenerates both files and fails when they change; CI runs the same generation and fails on any difference.
* `openapi-typescript` 7 declares a peer dependency on TypeScript 5; an npm `overrides` entry lets it use the project's TypeScript 6, which the generation and the type check exercise on every run.

### Consequences

* Good, because a changed route or schema that the frontend does not follow fails the type check.
* Good, because the generated file holds no runtime code.
* Bad, because the TypeScript peer-dependency override must be removed once `openapi-typescript` supports TypeScript 6 officially, and revisited if generation breaks.
* Bad, because request code is written by hand on top of the typed client (a few lines per route).

### Confirmation

The `api-client` pre-push hook and the CI step that regenerates the client and compares it with the committed files.

## Pros and Cons of the Options

### `@hey-api/openapi-ts`

* Good, because it generates ready-to-call functions and supports TypeScript 6.
* Bad, because version 0.99 depended on packages with critical and high advisories (`cross-spawn`, `js-yaml`).
* Bad, because it is pre-1.0 and generates runtime code we cannot edit.

### `orval`

* Good, because it can also generate data-fetching hooks.
* Bad, because it generates more runtime code and configuration than this small api needs.

## More Information

* openapi-typescript: https://openapi-ts.dev/
* FastAPI on generating clients: https://fastapi.tiangolo.com/advanced/generate-clients/
