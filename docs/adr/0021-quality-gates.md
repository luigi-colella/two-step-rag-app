---
status: superseded by ADR-0025
date: 2026-12-03
decision-makers: project maintainer
---

# Quality gates

## Context and Problem Statement

All code, edge cases and failure modes must be covered by automated tests, and no secret may reach the public repository. Code is written by humans and coding agents. Which checks run, where, and when?

## Decision Drivers

* 100% line and branch coverage, enforced, not aspirational.
* Every known failure mode named and tested.
* Fast, deterministic tests: no real LLM calls.
* The same checks locally and in CI, so a push is green before it reaches GitHub.
* Secrets caught before commit and again on the server.

## Considered Options

* Coverage gates + failure-mode catalogue + fakes + testcontainers + Playwright, with pre-commit hooks, gitleaks and GitHub push protection
* Coverage on lines only, without a failure-mode catalogue
* Tests that call real LLMs in CI

## Decision Outcome

Chosen option: the first, because it makes "fully tested" checkable and keeps the test suite deterministic.

**Tests**

* Backend: pytest + coverage with `--cov-branch --cov-fail-under=100`. Frontend: Vitest with 100% thresholds for lines, branches, functions and statements.
* [`docs/failure-modes.md`](../failure-modes.md) lists every failure mode with the test that covers it, under `backend/tests/failure_modes/` (frontend equivalents under `frontend/tests/`).
* Unit tests use `GenericFakeChatModel`, `DeterministicFakeEmbedding` and an in-memory message publisher.
* Integration tests use testcontainers (Postgres with pgvector, RabbitMQ).
* End-to-end tests run Playwright against the docker compose stack built from the release images.
* Answer quality is measured separately ([ADR-0020](0020-evaluations-with-langsmith-and-openevals.md)).

**Gates**

* pre-commit hooks — on commit: ruff (lint + format), gitleaks; on push: the full deterministic suite (pyright strict, pytest with coverage, frontend lint, typecheck and tests, gitleaks).
* CI runs the same checks and blocks merging when any fails ([ADR-0023](0023-public-repository-and-trunk-based-workflow.md)).
* GitHub secret scanning push protection is enabled.
* `.env` files are ignored; `.env.example` documents every variable without values.

### Consequences

* Good, because a red check names the problem before review.
* Bad, because 100% branch coverage requires deliberate design for testability (ports and fakes).
* Bad, because the pre-push hook takes longer than a plain push.

### Confirmation

CI configuration and `.pre-commit-config.yaml`.

## Pros and Cons of the Options

### Line coverage only

* Bad, because untested branches and unlisted failure modes slip through.

### Real LLMs in CI

* Bad, because results are non-deterministic, slow and consume quota.

Secret scanners considered: gitleaks (MIT) chosen; detect-secrets (Apache-2.0) and TruffleHog (AGPL-3.0) not chosen.

## More Information

* pre-commit: https://pre-commit.com
* gitleaks: https://github.com/gitleaks/gitleaks
* GitHub push protection: https://docs.github.com/en/code-security/secret-scanning/introduction/about-push-protection
* testcontainers-python: https://testcontainers-python.readthedocs.io
* LangChain fake models: https://docs.langchain.com/oss/python/langchain/test/unit-testing
