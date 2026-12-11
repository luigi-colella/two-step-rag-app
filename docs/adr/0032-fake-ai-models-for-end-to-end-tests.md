---
status: accepted
date: 2026-12-06
decision-makers: project maintainer
---

# Fake AI models for end-to-end tests

## Context and Problem Statement

The end-to-end tests run in a browser against the compose stack, locally and in CI ([ADR-0025](0025-quality-gates-with-pre-push-as-the-blocking-gate.md)). CI has no Gemini key: its stack runs with a placeholder, so no Document is embedded and no Question is answered there, and the chat scenarios (a Supported Answer, Not found, a Citation of a deleted Document) cannot run. How do the end-to-end tests get Answers in CI?

## Decision Drivers

* Testability: end-to-end tests must be deterministic and cover every chat scenario on every push, like the unit tests with their fake models.
* Security and cost: no AI credential in CI, no quota used by tests.
* The services under test must be the real ones: same image, same routes, same graph, same streaming.
* A fake must never answer real users by accident.

## Considered Options

* A setting that makes the api and the worker use deterministic fake models
* A Gemini key stored as a GitHub Actions secret for the end-to-end job
* Conversations seeded with SQL in CI, and the chat scenarios that need a model run only where a real key exists

## Decision Outcome

Chosen option: "A setting that makes the api and the worker use deterministic fake models", because it runs every scenario on every push with the real services, without credentials or quota.

* `FAKE_AI_MODELS` (default `false`), read by the api and the worker. When `true`, both embed with LangChain's `DeterministicFakeEmbedding` (768 dimensions, vectors seeded by the text) and the api answers with `FakeChatModel` (`base_langchain_rag.fake_models`): the rewrite step gets the last Question back, the answer step gets a fixed Answer citing `[1]`, streamed word by word. Answers show the model name `fake-chat-model`.
* Fake vectors of different texts are nearly orthogonal, so a Chunk passes the retrieval cutoff ([ADR-0030](0030-retrieval-cutoff-on-similarity-or-keyword-match.md)) only by full-text match: a Question whose words are all in a Chunk gets a Supported Answer, any other one is Not found by the cutoff. Tests choose their Questions accordingly.
* Everything else is real: the RAG graph, citation validation, storage, streaming, the worker's ingestion.
* Each service logs a warning at start when the setting is on. Only the CI end-to-end job sets it; compose passes it through, empty by default.

### Consequences

* Good, because CI runs every chat scenario end to end, deterministically, and Documents reach `indexed` there.
* Good, because no credential or quota is involved.
* Bad, because the application ships a test-only code path; a deployment that sets the variable answers with fakes (mitigated by the default, the warning and the visible model name).
* Bad, because the real models' behaviour (answer quality, latency, quota errors) is not covered end to end; unit tests cover the error paths and the evaluations ([ADR-0026](0026-evaluations-reported-on-main.md)) the quality.

### Confirmation

Unit tests of the fakes and of both services with the setting on; the CI end-to-end job runs with `FAKE_AI_MODELS=true`.

## Pros and Cons of the Options

### Gemini key as a GitHub Actions secret

* Good, because the real models are exercised.
* Bad, because answers vary between runs, every push spends quota, and a credential lives in CI.

### Seeded conversations, model scenarios only with a real key

* Good, because nothing test-only ships in the application.
* Bad, because CI would never run the Question and Not found scenarios, and seeded rows bypass the code that stores them.
