---
status: accepted
date: 2026-12-04
decision-makers: project maintainer
---

# Quality gates with pre-push as the blocking gate

## Context and Problem Statement

All code, edge cases and failure modes must be covered by automated tests, and no secret may reach the public repository. Code is written by humans and coding agents. [ADR-0021](0021-quality-gates.md) let CI block merges through pull requests; [ADR-0024](0024-direct-pushes-to-main-with-ci-on-every-push.md) replaced pull requests with direct pushes to `main`, so no merge is left for CI to block. Which checks run, where, and when, and which one blocks a change?

## Decision Drivers

* 100% line and branch coverage, enforced, not aspirational.
* Every known failure mode named and tested.
* Fast, deterministic tests: no real LLM calls.
* The same checks locally and in CI, so a push is green before it reaches GitHub.
* A blocking gate that still exists without pull requests.
* Secrets caught before commit and again on the server.

## Considered Options

* Coverage gates + failure-mode catalogue + fakes + testcontainers + Playwright, with the pre-push hook as the blocking gate, CI on every push to `main`, gitleaks and GitHub push protection
* The same, with CI as the blocking gate through required status checks
* Coverage on lines only, without a failure-mode catalogue
* Tests that call real LLMs in CI

## Decision Outcome

Chosen option: the first, because it makes "fully tested" checkable, keeps the test suite deterministic, and blocks a red change before it leaves the machine.

**Tests**

* Backend: pytest + coverage with `--cov-branch --cov-fail-under=100`. Frontend: Vitest with 100% thresholds for lines, branches, functions and statements.
* [`docs/failure-modes.md`](../failure-modes.md) lists every failure mode with the test that covers it, under `backend/tests/failure_modes/` (frontend equivalents under `frontend/tests/`).
* Unit tests use `GenericFakeChatModel`, `DeterministicFakeEmbedding` and an in-memory message publisher.
* Integration tests use testcontainers (Postgres with pgvector, RabbitMQ).
* End-to-end tests run Playwright against the docker compose stack built from the release images.
* Answer quality is measured separately ([ADR-0026](0026-evaluations-reported-on-main.md)).

**Gates**

* pre-commit hooks — on commit: ruff (lint + format), gitleaks; on push: the full deterministic suite (pyright strict, pytest with coverage, frontend lint, typecheck and tests, gitleaks).
* The pre-push hook is the blocking gate: a push leaves the machine only when the full suite is green. Hooks are never skipped.
* CI runs the same checks, plus the jobs that need a clean environment (image builds, end-to-end tests), on every push to `main`. CI reports; it does not block. A red run on `main` is fixed by the next push, before any other change ([ADR-0024](0024-direct-pushes-to-main-with-ci-on-every-push.md)).
* GitHub secret scanning push protection is enabled: it is the server-side gate for secrets.
* `.env` files are ignored; `.env.example` documents every variable without values.

### Consequences

* Good, because a red check names the problem before the change leaves the machine.
* Good, because every commit on `main` is checked again in a clean environment.
* Bad, because a failure that appears only in CI (environment differences, image builds, end-to-end tests) is already on `main` until the next push fixes it.
* Bad, because 100% branch coverage requires deliberate design for testability (ports and fakes).
* Bad, because the pre-push hook takes longer than a plain push.

### Confirmation

CI configuration (triggered on push to `main`) and `.pre-commit-config.yaml`; every commit on `main` has a CI run in the Actions tab.

## Pros and Cons of the Options

### CI as the blocking gate through required status checks

* Good, because nothing reaches `main` without green checks in a clean environment.
* Bad, because a required status check rejects direct pushes to `main`, which [ADR-0024](0024-direct-pushes-to-main-with-ci-on-every-push.md) chose.

### Line coverage only

* Bad, because untested branches and unlisted failure modes slip through.

### Real LLMs in CI

* Bad, because results are non-deterministic, slow and consume quota.

Secret scanners considered: gitleaks (MIT) chosen; detect-secrets (Apache-2.0) and TruffleHog (AGPL-3.0) not chosen.

## More Information

* Supersedes [ADR-0021](0021-quality-gates.md).
* pre-commit: https://pre-commit.com
* gitleaks: https://github.com/gitleaks/gitleaks
* GitHub push protection: https://docs.github.com/en/code-security/secret-scanning/introduction/about-push-protection
* testcontainers-python: https://testcontainers-python.readthedocs.io
* LangChain fake models: https://docs.langchain.com/oss/python/langchain/test/unit-testing
