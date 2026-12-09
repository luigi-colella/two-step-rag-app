# Architecture Decision Records

Decisions are recorded in [MADR 4.0](https://adr.github.io/madr) format. Rules: [ADR-0001](0001-record-decisions-with-madr.md). Only `accepted` ADRs are in force; an accepted ADR is never edited, only superseded by a new one.

| ADR | Title | Status |
|---|---|---|
| [0001](0001-record-decisions-with-madr.md) | Record architecture decisions with MADR 4.0 | accepted |
| [0002](0002-english-as-repository-language.md) | English as the repository language | accepted |
| [0003](0003-markdown-as-the-input-format.md) | Markdown as the input format | accepted |
| [0004](0004-english-corpus-and-questions.md) | English corpus and questions | accepted |
| [0005](0005-portable-docker-compose-stack.md) | Portable docker compose stack | accepted |
| [0006](0006-gemini-models-through-langchain.md) | Gemini models through LangChain | accepted |
| [0007](0007-two-step-rag-with-langgraph.md) | Two-step RAG with LangGraph | accepted |
| [0008](0008-deterministic-answer-reliability-signals.md) | Deterministic answer reliability signals | accepted |
| [0009](0009-pgvectorstore-hybrid-search-and-indexing.md) | PGVectorStore hybrid search and LangChain indexing | accepted |
| [0010](0010-heading-aware-chunking.md) | Heading-aware chunking | superseded by ADR-0029 |
| [0011](0011-document-lifecycle.md) | Document lifecycle | accepted |
| [0012](0012-duplicate-detection-by-content-fingerprint.md) | Duplicate detection by content fingerprint | accepted |
| [0013](0013-script-removal-at-upload.md) | Script removal at upload | accepted |
| [0014](0014-yaml-front-matter-handling.md) | YAML front matter handling | accepted |
| [0015](0015-messaging-with-rabbitmq-and-aio-pika.md) | Messaging with RabbitMQ and aio-pika | accepted |
| [0016](0016-scheduler-and-idempotent-worker-jobs.md) | Scheduler and idempotent worker jobs | accepted |
| [0017](0017-streaming-with-langchain-event-streaming.md) | Streaming with LangChain event streaming | accepted |
| [0018](0018-cloudscape-design-system.md) | Cloudscape design system | accepted |
| [0019](0019-observability-with-langsmith.md) | Observability with LangSmith | accepted |
| [0020](0020-evaluations-with-langsmith-and-openevals.md) | Evaluations with LangSmith and openevals | superseded by ADR-0026 |
| [0021](0021-quality-gates.md) | Quality gates | superseded by ADR-0025 |
| [0022](0022-tooling-and-monorepo.md) | Tooling and monorepo | accepted |
| [0023](0023-public-repository-and-trunk-based-workflow.md) | Public repository and trunk-based workflow | superseded by ADR-0024 |
| [0024](0024-direct-pushes-to-main-with-ci-on-every-push.md) | Direct pushes to main with CI on every push | superseded by ADR-0027 |
| [0025](0025-quality-gates-with-pre-push-as-the-blocking-gate.md) | Quality gates with pre-push as the blocking gate | accepted |
| [0026](0026-evaluations-reported-on-main.md) | Evaluations reported on main | superseded by ADR-0035 |
| [0027](0027-direct-pushes-to-main-without-a-ruleset.md) | Direct pushes to main without a ruleset | accepted |
| [0028](0028-per-ip-rate-limits-in-the-api.md) | Per-IP rate limits in the api | accepted |
| [0029](0029-langchain-markdown-splitting-and-unsupported-markdown.md) | LangChain Markdown splitting and rejection of unsupported Markdown | accepted |
| [0030](0030-retrieval-cutoff-on-similarity-or-keyword-match.md) | Retrieval cutoff on similarity or keyword match | accepted |
| [0031](0031-api-client-types-generated-with-openapi-typescript.md) | API client types generated with openapi-typescript | accepted |
| [0032](0032-fake-ai-models-for-end-to-end-tests.md) | Fake AI models for end-to-end tests | accepted |
| [0033](0033-evaluation-corpus-judge-and-runner.md) | Evaluation corpus, judge model and runner | superseded by ADR-0035 |
| [0034](0034-terminal-review-of-the-evaluation-dataset.md) | Terminal review of the evaluation dataset | superseded by ADR-0035 |
| [0035](0035-evaluations-in-langsmith-on-traced-runs.md) | Evaluations in LangSmith on traced runs | accepted |
| [0036](0036-conversation-deletion.md) | Conversation deletion | accepted |
