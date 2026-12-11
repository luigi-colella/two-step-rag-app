# AGENTS.md

base-langchain-rag: a web app to ask questions about uploaded Markdown documents, answered by a two-step RAG pipeline (LangChain/LangGraph) with validated citations. Python backend (`backend/`), React + Cloudscape frontend (`frontend/`), docker compose stack.

## Where to look

- **Starting or resuming work** → `PLAN.md` at the repository root, when present: current phase, next step, how to hand off. It is a local working file (git-ignored); update it before ending the session.
- **Changing code an ADR covers** → read the accepted ADRs in [`docs/adr/`](docs/adr/README.md) first. They record what was decided, why, and which alternatives were already rejected.
- **Naming anything** (code, UI text, docs) → [`docs/glossary.md`](docs/glossary.md).
- **Adding behaviour that can fail** → [`docs/failure-modes.md`](docs/failure-modes.md).

## Decisions

- Accepted ADRs are immutable. To change a decision, write a new ADR that supersedes it and set the old one's `status` to `superseded by ADR-NNNN`.
- Write a new ADR (MADR 4.0, next number) for any choice that is hard to reverse, would surprise a reader, or came from a real trade-off.
- When a needed decision is missing or an ADR seems wrong, stop and ask the maintainer.

## Before every push

Run the full deterministic gate and fix everything it reports:

```
uv run pre-commit run --all-files --hook-stage pre-push
```

Hooks always run; `--no-verify` is never used.

## Code rules

- Coverage stays at 100% lines and branches, backend and frontend. Every failure mode in `docs/failure-modes.md` has a test; a new failure mode gets a row and a test in the same change.
- Tests are deterministic: fake models (`GenericFakeChatModel`, `DeterministicFakeEmbedding`) and in-memory fakes in unit tests, testcontainers in integration tests, no real LLM calls.
- UI is built from Cloudscape components, layout components and design tokens only.
- Every committed file is in English.

## Public repository hygiene

The repository is public. Commit only project content: secrets stay in `.env` (ignored) and GitHub secrets, and committed files contain no personal or environment-specific details about the people working on it. Justify choices with general drivers (portability, maturity, licensing, operability, testability, security).

## Git workflow

Trunk-based, straight to `main`: commit on `main`, rebase on `origin/main` when it has moved, push. No server-side ruleset guards `main` ([ADR-0027](docs/adr/0027-direct-pushes-to-main-without-a-ruleset.md)), so these rules hold by discipline: history stays linear (no merge commits), and `main` is never force-pushed or deleted. GitHub Actions CI runs on every push to `main`; after pushing, check the run, and fix a red run with the next push before any other change. Creating or configuring the GitHub repository, its secrets or rulesets, and publishing anything outside the repository require the maintainer's explicit confirmation.
